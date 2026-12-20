"""Stats worker engine: validates analysis calls and returns PACT RunResult output."""
from __future__ import annotations

from .envelope import CONTRACT_VERSION, canonical_json, error_response, ok, sha256_hex
from .ttest import ENGINE, METHOD, StatsError, compute


class StatsEngine:
    def __init__(self):
        self.run_counter = 0
        self.events = []
        self.event_seq = 0

    def _trace(self):
        return f"stats-{self.run_counter + 1:04d}"

    def analyze(self, request):
        if not isinstance(request, dict):
            return error_response("invalid_request", "analysis request must be an object",
                                  reason="invalid_request", trace_id=self._trace())
        request_id = request.get("requestId")
        version = request.get("contractVersion")
        if not isinstance(version, str) or not version:
            return error_response("invalid_request", "missing contractVersion",
                                  reason="invalid_request", trace_id=self._trace(),
                                  request_id=request_id)
        try:
            major = int(version.split(".", 1)[0])
        except ValueError:
            return error_response("invalid_request", f"bad contractVersion {version!r}",
                                  reason="invalid_request", trace_id=self._trace(),
                                  request_id=request_id)
        if major != 1:
            return error_response("unsupported_version",
                                  f"contract major {major} is not supported",
                                  reason="unsupported_version", trace_id=self._trace(),
                                  details={"supportedMajor": 1, "got": version},
                                  actions=("none",), request_id=request_id)
        method = request.get("method", METHOD)
        if method != METHOD:
            return error_response("unsupported_operation", f"unsupported method {method!r}",
                                  reason="unsupported_method", details={"method": method},
                                  actions=("reselect",), trace_id=self._trace(),
                                  request_id=request_id)
        try:
            core = compute(request)
        except StatsError as exc:
            return error_response(exc.code, exc.message, reason=exc.reason,
                                  details=exc.details, recoverable=exc.recoverable,
                                  actions=exc.actions, trace_id=self._trace(),
                                  request_id=request_id)
        except Exception as exc:
            return error_response("internal_error", f"stats computation failed: {exc}",
                                  reason="internal_error", recoverable=True,
                                  actions=("retry",), trace_id=self._trace(),
                                  request_id=request_id)
        self.run_counter += 1
        run_id = request.get("runId") or f"run-stats-{self.run_counter:04d}"
        session_id = request.get("sessionId") or "prism-session"
        params_digest = "sha256:" + sha256_hex(canonical_json(core["parameters"]))
        values = core["values"]
        outputs = []
        for key in ("t", "df", "pValue", "ciLow", "ciHigh", "tCritical",
                    "mean1", "mean2", "difference", "variance1", "variance2"):
            outputs.append({"outputId": key, "kind": "number", "value": values[key],
                            "unit": None})
        self.event_seq += 1
        event = {"contractVersion": CONTRACT_VERSION,
                 "eventId": f"stats-evt-{self.event_seq:04d}", "seq": self.event_seq,
                 "type": "RunCompleted", "sessionId": session_id, "runId": run_id,
                 "versionVector": {"input": core["inputDigest"]},
                 "payload": {"method": METHOD, "pValue": values["pValue"]}}
        self.events.append(event)
        resp = ok(
            sessionId=session_id, runId=run_id, status="succeeded",
            method=core["method"], methodLabel=core["methodLabel"],
            parameters=core["parameters"], engine=dict(ENGINE),
            precision=core["precision"], inputDigest=core["inputDigest"],
            inputVersions={"input": core["inputDigest"]},
            currentVersions={"input": core["inputDigest"]},
            paramsDigest=params_digest, outputs=outputs, diagnostics=[],
            applied=True, historyOnly=False,
            groups=core["groups"], sampleSizes=core["sampleSizes"],
            values=values, extra=core["extra"],
            exclusions=core["exclusions"], emptyCells=core["emptyCells"],
            event=event,
        )
        if request_id:
            resp["requestId"] = request_id
        return resp

    # convenience alias matching editor port terminology
    def run_ttest(self, request):
        return self.analyze(request)
