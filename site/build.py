"""Export the completed experiment into a self-contained, credential-free static site."""
import json
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def export_run(cfg, out, ledger):
    source = ROOT / "runs" / cfg["run_id"]
    result = json.loads((source / "results.json").read_text(encoding="utf-8"))
    if result.get("state") != "complete" or len(result["records"]) != 45:
        raise ValueError("A complete, real experiment with 45 decisions is required")
    data = {k: result[k] for k in ("state", "completed_at", "config", "dataset_hash", "limitations", "summary", "benchmark")}
    if (source / "provenance.json").exists():
        data["provenance"] = json.loads((source / "provenance.json").read_text(encoding="utf-8"))
    days = {record["decision_date"] for record in result["records"]}
    logs = {log["cache_id"]: log for record in result["records"] for log in record["logs"]}
    data["cost"] = {
        "billed": sum(log.get("cost_usd") or 0 for log in logs.values()),
        "reserved": sum(e["reserved"] for e in ledger["entries"].values()
                        if "cost" not in e and (e.get("run_id") == cfg["run_id"] if e.get("run_id") else cfg["implementation"] != "upstream_modified")
                        and len(e.get("stage", "").split("/")) > 2
                        and e["stage"].split("/")[2] in days),
        "note": "Billed usage for this run's recorded stages; reservations include failed attempts on its decision dates.",
    }
    data["download_path"] = f"data/{cfg['run_id']}.json"
    data["records"] = []
    for original in result["records"]:
        record = {k: original[k] for k in ("framework", "stock", "decision_date", "cutoff_utc", "observation", "decision", "execution", "behaviour")}
        record["logs"] = []
        for log in original["logs"]:
            exported = {k: log.get(k) for k in
                        ("cache_id", "stage", "model", "provider", "created_at", "usage", "cost_usd", "prompt", "text", "output", "validation")}
            native = log.get("native_response", {})
            if native.get("choices"):
                choice = native["choices"][0]
                message = choice.get("message", {})
                exported["response_message"] = {k: message[k] for k in ("role", "content", "tool_calls") if k in message}
                exported["finish_reason"] = choice.get("finish_reason")
                if message.get("tool_calls"):
                    exported["output"] = {"summary": message.get("content") or "Native tool requests",
                                          "tool_calls": message["tool_calls"]}
            record["logs"].append(exported)
        image_name = f"{record['stock']}_{record['decision_date']}.png"
        image_path = source / "charts" / image_name
        if not image_path.is_file():
            raise ValueError(f"Missing historical chart: {image_name}")
        for base in (HERE, out):
            chart_dir = base / "charts" / cfg["run_id"]
            chart_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(image_path, chart_dir / image_name)
        record["chart"] = f"charts/{cfg['run_id']}/{image_name}"
        data["records"].append(record)
    return data


def build():
    out = HERE / "dist"
    for base in (HERE, out):
        (base / "data").mkdir(parents=True, exist_ok=True)
    for name in ("index.html", "app.js", "style.css"):
        shutil.copyfile(HERE / name, out / name)
    ledger = json.loads((ROOT / "runs" / "budget.json").read_text(encoding="utf-8"))
    config_names = ["experiment_september.json", "experiment.json"]
    upstream_config = ROOT / "experiment_september_upstream.json"
    if upstream_config.exists():
        cfg = json.loads(upstream_config.read_text(encoding="utf-8"))
        result_path = ROOT / "runs" / cfg["run_id"] / "results.json"
        # Incomplete pilots and blocked runs must never appear as completed results.
        if result_path.exists() and json.loads(result_path.read_text(encoding="utf-8")).get("state") == "complete":
            config_names.insert(0, upstream_config.name)
    configs = [json.loads((ROOT / name).read_text(encoding="utf-8")) for name in config_names]
    runs = [export_run(cfg, out, ledger) for cfg in configs]
    bundle = {"schema_version": 2, "default_run": runs[0]["config"]["run_id"], "runs": runs}
    payload = json.dumps(bundle, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    # No environment file or credential is part of the export; fail if a known key occurs.
    from dotenv import dotenv_values
    for value in dotenv_values(ROOT / ".env").values():
        if value and len(value) > 12 and value in payload:
            raise ValueError("Credential detected in export")
    # A classic script works over both file:// and HTTP, unlike fetch of local JSON.
    script = "window.TRADING_LAB_EXPERIMENTS = " + payload.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029") + ";\nwindow.TRADING_LAB_DATA = window.TRADING_LAB_EXPERIMENTS.runs[0];\n"
    for base in (HERE, out):
        (base / "data" / "experiments.json").write_text(payload, encoding="utf-8")
        (base / "data" / "experiment.json").write_text(json.dumps(runs[0], ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        for run in runs:
            (base / run["download_path"]).write_text(json.dumps(run, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        (base / "data" / "experiment.js").write_text(script, encoding="utf-8")
    print(f"Built {len(runs)} runs: {sum(len(run['records']) for run in runs)} decisions, "
          f"{sum(len(r['logs']) for run in runs for r in run['records'])} stages, "
          f"{sum(len(run['records']) // 3 for run in runs)} historical charts.")


if __name__ == "__main__":
    build()
