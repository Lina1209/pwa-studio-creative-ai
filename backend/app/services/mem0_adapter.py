"""Legacy import guard.

Direct Mem0 OSS access was removed. All runtime access must go through
Mem0GatewayClient over mutually authenticated TLS.
"""
class Mem0OssAdapter:
    def __init__(self, *_args, **_kwargs):
        raise RuntimeError("Direct Mem0 OSS access is disabled; use Mem0GatewayClient.")
