//! Start and supervise the private Python service and all of its descendants.
use std::{
    env,
    error::Error,
    fs::{self, File},
    io::{self, BufRead, BufReader, Write},
    os::windows::{
        io::{AsRawHandle, FromRawHandle, OwnedHandle},
        process::CommandExt,
    },
    path::{Path, PathBuf},
    process::{Command, Stdio},
    ptr,
    sync::{
        atomic::{AtomicBool, AtomicU16, Ordering::SeqCst},
        mpsc,
    },
    thread,
    time::{Duration, Instant},
};
use tauri::{Manager, WebviewWindow};
use windows_sys::Win32::System::{
    JobObjects::{
        AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation,
        SetInformationJobObject, JOBOBJECT_EXTENDED_LIMIT_INFORMATION,
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    },
    Threading::CREATE_NO_WINDOW,
};

#[derive(Default)]
pub struct Session {
    pub port: AtomicU16,
    pub closing: AtomicBool,
}

// Only the desktop process owns this handle. Windows closes it even if the
// desktop process crashes, taking down Python, the GPU worker and FFmpeg.
fn process_group() -> io::Result<OwnedHandle> {
    // SAFETY: no inherited handle or object name. Transfer the valid handle
    // once to OwnedHandle. The system copies the limits during the call.
    unsafe {
        let raw = CreateJobObjectW(ptr::null(), ptr::null());
        if raw.is_null() {
            return Err(io::Error::last_os_error());
        }
        let job = OwnedHandle::from_raw_handle(raw);
        let mut limits = JOBOBJECT_EXTENDED_LIMIT_INFORMATION::default();
        limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        if SetInformationJobObject(
            job.as_raw_handle(),
            JobObjectExtendedLimitInformation,
            ptr::from_ref(&limits).cast(),
            size_of_val(&limits) as u32,
        ) == 0
        {
            return Err(io::Error::last_os_error());
        }
        Ok(job)
    }
}

fn location(variable: &str, default: PathBuf) -> PathBuf {
    if cfg!(debug_assertions) {
        if let Some(path) = env::var_os(variable) {
            return PathBuf::from(path);
        }
    }
    default
}

fn ready_port(message: &str) -> Option<u16> {
    let port = message.strip_prefix("STUDIO_READY ")?.parse().ok()?;
    (port >= 1024).then_some(port)
}

pub fn supervise(
    window: &WebviewWindow,
    session: &Session,
    log: &Path,
    checks: mpsc::Receiver<mpsc::Sender<bool>>,
) -> Result<(), Box<dyn Error>> {
    let root = window.path().resource_dir()?;
    let runtime = root.join("runtime");
    let python = location("STUDIO_PYTHON", runtime.join("python.exe"));
    let service = location("STUDIO_SERVICE_DIR", root.join("service"));
    let script = service.join("audiobook_studio/desktop/server.py");
    for required in [&python, &script] {
        if !required.is_file() {
            return Err(format!("Missing file: {}", required.display()).into());
        }
    }

    let mut paths = vec![runtime.join("Scripts"), root.join("tools")];
    paths.extend(env::split_paths(&env::var_os("PATH").unwrap_or_default()));
    fs::create_dir_all(log.parent().unwrap())?;
    let group = process_group()?;
    let mut child = Command::new(python)
        .args(["-X", "utf8", "-u", "-m", "audiobook_studio.desktop.server"])
        .current_dir(service)
        .env("PATH", env::join_paths(paths)?)
        .env("PYTHONNOUSERSITE", "1")
        .env_remove("PYTHONHOME")
        .env_remove("PYTHONPATH")
        .creation_flags(CREATE_NO_WINDOW)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(File::create(log)?)
        .spawn()?;

    // SAFETY: both handles remain live and refer to the job and its child.
    if unsafe { AssignProcessToJobObject(group.as_raw_handle(), child.as_raw_handle()) } == 0 {
        let error = io::Error::last_os_error();
        let _ = child.kill();
        let _ = child.wait();
        return Err(error.into());
    }

    // Keep blocking pipe reads off the UI and supervision threads. Ignore
    // third-party stdout chatter instead of ever treating it as a URL.
    let stdout = child.stdout.take().unwrap();
    let (tx, rx) = mpsc::channel();
    thread::spawn(move || {
        for line in BufReader::new(stdout).lines().map_while(Result::ok) {
            if line.starts_with("STUDIO_") && tx.send(line).is_err() {
                return;
            }
        }
    });

    let start = Instant::now();
    let mut pending = std::collections::VecDeque::new();
    while !session.closing.load(SeqCst) {
        if let Some(status) = child.try_wait()? {
            return Err(format!("The local service stopped unexpectedly ({status}).").into());
        }
        if session.port.load(SeqCst) != 0 {
            if let Ok(reply) = checks.try_recv() {
                child.stdin.as_mut().unwrap().write_all(b"?")?;
                pending.push_back(reply);
            }
        }
        let line = match rx.recv_timeout(Duration::from_millis(150)) {
            Ok(line) => line,
            Err(mpsc::RecvTimeoutError::Timeout) => String::new(),
            Err(mpsc::RecvTimeoutError::Disconnected) => {
                return Err("The local service closed its connection.".into())
            }
        };
        if session.port.load(SeqCst) == 0 {
            if let Some(port) = ready_port(&line) {
                session.port.store(port, SeqCst);
                window.navigate(format!("http://127.0.0.1:{port}/studio/").parse()?)?;
            } else if start.elapsed() >= Duration::from_secs(60) {
                return Err("Timed out opening the library.".into());
            }
        } else if matches!(line.as_str(), "STUDIO_BUSY 0" | "STUDIO_BUSY 1") {
            // Keep replies in order even when an earlier dialog timed out.
            if let Some(reply) = pending.pop_front() {
                let _ = reply.send(line == "STUDIO_BUSY 1");
            }
        }
    }

    // EOF requests graceful shutdown. Dropping the job handles hung workers.
    drop(child.stdin.take());
    let stop = Instant::now();
    while child.try_wait()?.is_none() && stop.elapsed() < Duration::from_secs(8) {
        thread::sleep(Duration::from_millis(100));
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn accepts_only_a_nonprivileged_port() {
        assert_eq!(ready_port("STUDIO_READY 62341"), Some(62341));
        for bad in ["0", "80", "65536", "8080/", "127.0.0.1:8000", ""] {
            assert_eq!(ready_port(&format!("STUDIO_READY {bad}")), None);
        }
    }
}
