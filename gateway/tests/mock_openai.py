from http.server import BaseHTTPRequestHandler, HTTPServer
import json

class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/v1/embeddings":
            self.send_error(404)
            return
        size=int(self.headers.get("Content-Length","0"))
        body=json.loads(self.rfile.read(size) or b"{}")
        inputs=body.get("input",[])
        if isinstance(inputs,str): inputs=[inputs]
        data=[{"object":"embedding","index":i,"embedding":[0.001]*1536} for i,_ in enumerate(inputs)]
        payload={"object":"list","data":data,"model":body.get("model","text-embedding-3-small"),"usage":{"prompt_tokens":1,"total_tokens":1}}
        raw=json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)
    def log_message(self,*args): pass

HTTPServer(("0.0.0.0",8000),Handler).serve_forever()
