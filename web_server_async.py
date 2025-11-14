import uasyncio as asyncio
import ujson
import utime
import os

sample_time = 5             
_latest = {'ph': None, 'temp': None, 'flow': None}
_elapsed_new = None          
_csv_file = 'data_log.csv'

def _ensure_csv_header():
    try:
        st = os.stat(_csv_file)
        if st[6] == 0:
            raise OSError
    except OSError:
        with open(_csv_file, 'w') as f:
            f.write('ts,ph,temp,flow,elapsed_s\n')

def log_row(ph, temp, flow, elapsed=None):
    _ensure_csv_header()
    ts = utime.time()  
    with open(_csv_file, 'a') as f:
        row = '{},{},{},{},{}\n'.format(ts, ph, temp, flow, '' if elapsed is None else elapsed)
        f.write(row)


def set_sample_time(v):
    global sample_time
    try:
        v = int(v)
        if v < 1: v = 1
        sample_time = v
        return True
    except:
        return False

def set_elapsed(value):
    """Call this from your code when elapsed_s changes.
       The server will include this elapsed value once on next /data call.
    """
    global _elapsed_new, _latest
    _elapsed_new = value

    log_row(_latest.get('ph'), _latest.get('temp'), _latest.get('flow'), value)

async def handle(reader, writer):
    try:
        req = await reader.readline()
        if not req:
            await writer.aclose(); return
        try:
            method, path, proto = req.decode().split()
        except:
            await writer.aclose(); return
        while True:
            h = await reader.readline()
            if not h or h == b'\r\n':
                break
        if path == '/' or path.startswith('/?') or path == '/index.html':
            try:
                with open('pagina_web.html', 'rb') as f:
                    body = f.read()
                writer.write(b'HTTP/1.0 200 OK\r\nContent-Type: text/html\r\n\r\n')
                writer.write(body)
            except Exception as e:
                writer.write(b'HTTP/1.0 500 Internal Server Error\r\n\r\n')
            await writer.drain()
            await writer.aclose()
            return

        if path.startswith('/data'):
            global _elapsed_new, _latest, sample_time
            payload = {
                'sample_time': sample_time,
                'ph': _latest.get('ph'),
                'temp': _latest.get('temp'),
                'flow': _latest.get('flow'),
            }
            if _elapsed_new is not None:
                payload['elapsed'] = _elapsed_new
                _elapsed_new = None
            b = ujson.dumps(payload)
            hdr = 'HTTP/1.0 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\n\r\n'.format(len(b))
            writer.write(hdr.encode() + b.encode())
            await writer.drain()
            await writer.aclose()
            return

        if path.startswith('/set_sample'):
            q = ''
            if '?' in path:
                q = path.split('?',1)[1]
            v = None
            for part in q.split('&'):
                if part.startswith('value='):
                    v = part.split('=',1)[1]
            ok = False
            if v is not None:
                ok = set_sample_time(v)
            res = {'ok': bool(ok), 'sample_time': sample_time}
            b = ujson.dumps(res)
            hdr = 'HTTP/1.0 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\n\r\n'.format(len(b))
            writer.write(hdr.encode() + b.encode())
            await writer.drain()
            await writer.aclose()
            return

        if path.startswith('/download_csv'):
            try:
                with open(_csv_file, 'rb') as f:
                    body = f.read()
                hdr = ('HTTP/1.0 200 OK\r\nContent-Type: text/csv\r\n'
                       'Content-Disposition: attachment; filename="data_log.csv"\r\n'
                       'Content-Length: {}\r\n\r\n').format(len(body))
                writer.write(hdr.encode() + body)
            except Exception as e:
                writer.write(b'HTTP/1.0 404 Not Found\r\n\r\nCSV not found')
            await writer.drain()
            await writer.aclose()
            return

        writer.write(b'HTTP/1.0 404 Not Found\r\n\r\n')
        await writer.drain()
        await writer.aclose()
    except Exception as e:
        try:
            await writer.aclose()
        except:
            pass

async def start_server(host='0.0.0.0', port=80):
    _ensure_csv_header()
    loop = asyncio.get_event_loop()
    await asyncio.start_server(handle, host, port)