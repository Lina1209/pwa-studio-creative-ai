from pathlib import Path


source = Path("app.js").read_text(encoding="utf-8")
start = source.index("const stopKatiRealtime")
end = source.index("const appendKatiRealtimeTranscript", start)
stop_body = source[start:end]

assert "katiRealtimeBusy = false;" in stop_body, (
    "canceling voice startup must clear the busy flag immediately"
)
assert "katiRealtimeRunId += 1;" in stop_body, (
    "canceling voice startup must invalidate pending async work"
)

start_body = source.index("const startKatiRealtime")
permission_request = source.index("await navigator.mediaDevices.getUserMedia", start_body)
stale_stream_guard = source.index("if (runId !== katiRealtimeRunId)", permission_request)
assert "stream.getTracks().forEach(track => track.stop())" in source[
    stale_stream_guard : stale_stream_guard + 300
], "a late microphone permission result must stop its tracks"

finally_guard = source.index("finally {", start_body)
finally_end = source.index("\n    }\n  };", finally_guard)
finally_body = source[finally_guard:finally_end]
assert "if (runId === katiRealtimeRunId)" in finally_body, (
    "stale startup cleanup must not mutate a newer voice session"
)

print("Kati voice cancellation lifecycle contract: OK")
