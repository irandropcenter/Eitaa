# -*- coding: utf-8 -*-
"""پروفایل‌های شغلی: ذخیره/بارگذاری چند ترکیب «مبدا → مقصدها → بازه»."""

JOB_FIELDS = ("source_channel", "targets", "platforms_enabled",
              "date_from", "date_to", "replacements")


def snapshot(cfg: dict, name: str) -> dict:
    job = {"name": (name or "").strip() or "شغل بدون نام"}
    for f in JOB_FIELDS:
        v = cfg.get(f)
        job[f] = list(v) if isinstance(v, list) else dict(v) if isinstance(v, dict) else v
    return job


def save_job(cfg: dict, idx: int, name: str) -> int:
    jobs = cfg.setdefault("jobs", [])
    job = snapshot(cfg, name)
    if 0 <= idx < len(jobs):
        jobs[idx] = job
    else:
        jobs.append(job)
    return len(jobs) - 1


def load_job(cfg: dict, idx: int) -> dict:
    jobs = cfg.get("jobs") or []
    if not (0 <= idx < len(jobs)):
        raise IndexError("شغلی با این شماره نیست")
    job = jobs[idx]
    for f in JOB_FIELDS:
        if f in job:
            v = job[f]
            cfg[f] = list(v) if isinstance(v, list) else dict(v) if isinstance(v, dict) else v
    cfg["active_job"] = idx
    return job


def delete_job(cfg: dict, idx: int):
    jobs = cfg.setdefault("jobs", [])
    if 0 <= idx < len(jobs):
        jobs.pop(idx)
    if cfg.get("active_job", 0) >= len(jobs):
        cfg["active_job"] = 0


def job_names(cfg: dict):
    return [j.get("name", f"شغل {i+1}") for i, j in enumerate(cfg.get("jobs") or [])]
