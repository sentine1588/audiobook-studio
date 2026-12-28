"""Native Qwen batch generation and local throughput benchmarking."""
import json
import os
from pathlib import Path
import time

from . import speech as book


def batch_worker(conn, refs):
    try:
        import torch
        from qwen_tts import Qwen3TTSModel
        if not torch.cuda.is_available():
            raise RuntimeError("CUDA unavailable")
        model = Qwen3TTSModel.from_pretrained(
            book.model_source(book.MODEL), device_map="cuda:0", dtype=torch.bfloat16,
            attn_implementation="sdpa")
        prompts = {}
        # Do reference encoding before reporting readiness, so benchmarking
        # does not give later batch sizes an unfair warm-cache advantage.
        for role, (ref, transcript) in refs.items():
            prompts[role] = model.create_voice_clone_prompt(
                ref_audio=ref, ref_text=transcript, x_vector_only_mode=False)[0]
        conn.send(("ready", torch.cuda.get_device_name(0)))
        while True:
            job = conn.recv()
            if job is None:
                break
            items, paths, seed, timeout = job
            hook = None
            try:
                torch.manual_seed(seed)
                torch.cuda.synchronize()
                torch.cuda.reset_peak_memory_stats()
                start = time.perf_counter()
                deadline = time.monotonic() + timeout

                def check_time(*_):
                    if time.monotonic() > deadline:
                        raise TimeoutError("Speech generation exceeded time budget")

                talker = getattr(getattr(model, "model", None), "talker", None)
                if talker is not None:
                    hook = talker.register_forward_hook(check_time)
                kwargs = dict(non_streaming_mode=False, temperature=.75,
                              top_p=.95, repetition_penalty=1.05)
                with torch.inference_mode():
                    if len(items) == 1:
                        x = items[0]
                        wavs, sr = model.generate_voice_clone(
                            text=x["text"], language="English",
                            voice_clone_prompt=[prompts[x["role"]]], **kwargs)
                    else:
                        wavs, sr = model.generate_voice_clone(
                            text=[x["text"] for x in items],
                            language=["English"] * len(items),
                            voice_clone_prompt=[prompts[x["role"]] for x in items],
                            **kwargs)
                torch.cuda.synchronize()
                qwen = time.perf_counter() - start
                if len(wavs) != len(items):
                    raise ValueError("Unexpected batch output count")
                rows = []
                for x, path, wav in zip(items, paths, wavs):
                    try:
                        pcm = book.audio_pcm(wav, sr)
                        book.write_pcm(Path(path), pcm)
                        rows.append(dict(id=x["id"], seconds=len(pcm)/2/book.RATE))
                    except ValueError as exc:
                        rows.append(dict(id=x["id"], seconds=0, reason=str(exc)))
                conn.send(("ok", dict(rows=rows, qwen_seconds=qwen,
                                      peak_reserved_gib=torch.cuda.max_memory_reserved()/2**30)))
            except (TimeoutError, ValueError, RuntimeError, TypeError) as exc:
                # A timed-out or failed batch can leave model state unusable.
                conn.send(("retry", str(exc)))
                break
            finally:
                if hook is not None:
                    hook.remove()
    except (KeyboardInterrupt, EOFError, BrokenPipeError):
        pass
    except Exception:
        import traceback
        conn.send(("fatal", traceback.format_exc()))
    finally:
        conn.close()


def ordered(items):
    # Similar speech lengths limit padding and waiting for the longest clip.
    return sorted(items, key=lambda x: (len(book.words(x["text"])), x["id"]))


def batches(items, size):
    items = ordered(items)
    for i in range(0, len(items), size):
        yield items[i:i+size]


def evaluate(engine, group, paths, hear, timeout):
    seed = int.from_bytes(os.urandom(4), "big")
    start = time.perf_counter()
    kind, result = engine.run((group, [str(p) for p in paths], seed, timeout))
    elapsed = time.perf_counter() - start
    stats = dict(qwen_seconds=elapsed, verification_seconds=0., peak_reserved_gib=0.)
    rows = []
    if kind != "ok":
        engine.close()
        for x, p in zip(group, paths):
            rows.append(dict(item=x, seed=seed, batch_size=len(group), seconds=0.,
                             heard="", reason=str(result), take=p.name,
                             elapsed=elapsed, verification_seconds=0.))
        return rows, stats
    stats["qwen_seconds"] = result["qwen_seconds"]
    stats["peak_reserved_gib"] = result["peak_reserved_gib"]
    for x, p, row in zip(group, paths, result["rows"], strict=True):
        if row["id"] != x["id"]:
            raise RuntimeError("Unexpected clip order returned by batch worker")
        sec, heard = row["seconds"], ""
        t = time.perf_counter()
        timed_words = []
        if not row.get("reason") and 0 < sec < 29:
            timed = getattr(hear, "with_word_times", None)
            if callable(timed):
                heard, timed_words = timed(p)
            else:
                heard = hear(p)
        verify = time.perf_counter()-t
        stats["verification_seconds"] += verify
        reason = row.get("reason") or book.grade(x, sec, heard)
        rows.append(dict(item=x, seed=seed, batch_size=len(group), seconds=sec,
                         heard=heard, reason=reason, take=p.name,
                         elapsed=elapsed, verification_seconds=verify,
                         word_times=timed_words))
    return rows, stats


def sample(plans, numbers):
    all_items = [dict(x, id=f"c{n:02d}-{x['id']}") for n in numbers for x in plans[n]]
    # Include voices spanning the selected chapters and varied lengths.
    by_role = {}
    for x in all_items:
        by_role.setdefault(x["role"], []).append(x)
    picked = []
    for role in sorted(by_role):
        group = ordered(by_role[role])
        picked.append(group[len(group)//2])
    remaining = ordered([x for x in all_items if x["id"] not in {p["id"] for p in picked}])
    n = min(16, len(all_items))-len(picked)
    if n > 0:
        # Deterministic evenly spaced ranks, across the full length range.
        for i in range(n):
            picked.append(remaining[min(len(remaining)-1, (2*i+1)*len(remaining)//(2*n))])
    return ordered(picked)


def benchmark(engine, refs, items, hear, root, timeout):
    sig = dict(items=items, voice_hashes={r: book.voice_hash(refs[r]) for r in sorted(refs)},
               model=book.MODEL, script=book.digest(Path(__file__).read_bytes()),
               torch_and_qwen_settings="SDPA-original-bfloat16", sizes=[1, 2, 4, 8])
    key = book.digest(json.dumps(sig, sort_keys=True).encode())[:12]
    out = root / "batch_benchmark" / key
    out.mkdir(parents=True, exist_ok=True)
    summary = out / "summary.json"
    if summary.is_file():
        cached = json.loads(summary.read_text(encoding="utf8"))
        if cached.get("signature") == sig and "selected_size" in cached:
            print("Using prior benchmark:", summary, flush=True)
            return cached
    results = []
    for size in (1, 2, 4, 8):
        d = out / f"size_{size}"
        d.mkdir(exist_ok=True)
        print(f"Benchmark: batch size {size}", flush=True)
        # One warm-up per size, with enough distinct voices to initialize prompt cache.
        warm = items[:size]
        warm_paths = [d / f"warm-{x['id']}.wav" for x in warm]
        k, value = engine.run((warm, [str(p) for p in warm_paths], 42, timeout))
        if k != "ok":
            engine.close()
            results.append(dict(size=size, error=str(value)))
            continue
        start = time.perf_counter()
        rows = []
        totals = dict(qwen_seconds=0., verification_seconds=0., peak_reserved_gib=0.)
        for group in batches(items, size):
            paths = [d / (x["id"]+".wav") for x in group]
            group_rows, stats = evaluate(engine, group, paths, hear, timeout)
            rows.extend(group_rows)
            for key2 in ("qwen_seconds", "verification_seconds"):
                totals[key2] += stats[key2]
            totals["peak_reserved_gib"] = max(totals["peak_reserved_gib"], stats["peak_reserved_gib"])
            print(
                f"  {len(rows)}/{len(items)} tested, {sum(not row['reason'] for row in rows)} passed", flush=True)
        wall = time.perf_counter()-start
        passed = sum(not row["reason"] for row in rows)
        r = dict(size=size, tested=len(items), passed=passed, wall_seconds=wall,
                 accepted_per_second=passed/max(wall, .001), **totals)
        results.append(r)
        book.save_json(d/"results.json", dict(summary=r, clips=rows))
    baseline = next((r for r in results if r["size"] == 1 and "wall_seconds" in r), None)
    if not baseline:
        raise RuntimeError("Sequential benchmark failed; check Qwen before rendering.")
    # Require at least the baseline pass count and 90% of all sampled clips.
    eligible = [r for r in results if "wall_seconds" in r and
                r["passed"] >= baseline["passed"] and r["passed"] >= .90*len(items)]
    winner = max(eligible, key=lambda r: r["accepted_per_second"]) if eligible else baseline
    if winner["accepted_per_second"] < 1.05*baseline["accepted_per_second"]:
        winner = baseline
    for r in results:
        if "wall_seconds" in r:
            r["speedup_vs_1"] = r["accepted_per_second"]/max(baseline["accepted_per_second"], 1e-9)
            print(f"Batch {r['size']}: {r['wall_seconds']:.1f}s | "
                  f"{r['passed']}/{r['tested']} passed | {r['speedup_vs_1']:.2f}x accepted-clip throughput",
                  flush=True)
        else:
            print(f"Batch {r['size']}: failed ({r['error']})", flush=True)
    print("Selected batch size:", winner["size"], flush=True)
    result = dict(signature=sig, results=results, selected_size=winner["size"])
    book.save_json(summary, result)
    print("Benchmark report:", summary, flush=True)
    return result
