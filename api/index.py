"""Nitro Arcade Vercel API. Google Sheet is the only score store."""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler

SHEET_URL = os.environ.get('NITRO_SHEET_WEB_APP_URL', 'https://script.google.com/macros/s/AKfycbyd02d484A2GufPCk-8brNFtZ0IQ03Hq6stqFpXUrt2K9b3NKuufMfq9D0ajAenGd62/exec')
BRIDGE_KEY = os.environ.get('NITRO_SHEET_BRIDGE_KEY', '')
SESSION_KEY = os.environ.get('NITRO_SESSION_KEY', '')
GAMES = range(5)
GAME_NAMES = ('Scope Creep', 'Blocker Breakout', 'Requirements Sweeper', 'Status Invaders', 'Pac-PM')


def sheet_request(rows=None):
    if not (BRIDGE_KEY and SESSION_KEY):
        raise RuntimeError('Server environment is incomplete')
    if not SHEET_URL.startswith('https://script.google.com/macros/s/'):
        raise RuntimeError('Invalid Sheet bridge URL')
    if rows is None:
        url = SHEET_URL + ('&' if '?' in SHEET_URL else '?') + urllib.parse.urlencode({'key': BRIDGE_KEY})
        request = urllib.request.Request(url)
    else:
        payload = json.dumps({'key': BRIDGE_KEY, 'rows': rows}).encode()
        request = urllib.request.Request(SHEET_URL, data=payload, headers={'Content-Type': 'text/plain;charset=utf-8'})
    with urllib.request.urlopen(request, timeout=12) as response:
        result = json.load(response)
    if result.get('error'):
        raise RuntimeError('Sheet bridge rejected request')
    return result


def sign(payload):
    raw = base64.urlsafe_b64encode(json.dumps(payload, separators=(',', ':')).encode()).decode().rstrip('=')
    mac = hmac.new(SESSION_KEY.encode(), raw.encode(), hashlib.sha256).hexdigest()
    return raw + '.' + mac


def session(cookie):
    try:
        raw, mac = cookie.split('.', 1)
        good = hmac.new(SESSION_KEY.encode(), raw.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(mac, good):
            raise ValueError()
        data = json.loads(base64.urlsafe_b64decode(raw + '=' * (-len(raw) % 4)))
        if not isinstance(data.get('id'), str) or len(data['id']) < 16:
            raise ValueError()
        return data
    except Exception:
        return {'id': secrets.token_urlsafe(24), 'name': '', 'company': '', 'avatar': 0}


def safe_text(value, limit):
    if not isinstance(value, str) or len(value.strip()) > limit:
        raise ValueError('Invalid text')
    return value.strip()


class handler(BaseHTTPRequestHandler):
    def respond(self, status, data, cookie=None):
        body = json.dumps(data, separators=(',', ':')).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        if cookie:
            self.send_header('Set-Cookie', 'nitro_session=' + sign(cookie) + '; Path=/; Max-Age=31536000; HttpOnly; ' + ('' if self.headers.get('Host', '').startswith(('localhost:', '127.0.0.1:')) else 'Secure; ') + 'SameSite=Lax')
        self.end_headers()
        self.wfile.write(body)

    def current(self):
        from http.cookies import SimpleCookie
        jar = SimpleCookie()
        try:
            jar.load(self.headers.get('Cookie', ''))
        except Exception:
            pass
        return session(jar['nitro_session'].value if 'nitro_session' in jar else '')

    def rows(self):
        return sheet_request()['rows']

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        user = self.current()
        if path == '/api/status':
            try:
                self.rows()
                return self.respond(200, {'sheet': True, 'ready': True}, user)
            except Exception:
                return self.respond(503, {'sheet': False, 'ready': False}, user)
        try:
            rows = self.rows()
        except Exception:
            return self.respond(503, {'error': 'Leaderboard temporarily unavailable'}, user)
        if path == '/api/profile':
            mine = [r for r in rows if r.get('player') == user['id']]
            best = {}
            for row in mine:
                game = int(row.get('game', -1))
                score = int(row.get('score', 0))
                if game in GAMES and score > best.get(game, 0):
                    best[game] = score
            profile = {'name': user['name'], 'company': user['company'], 'avatar': user['avatar'], 'posted': any(r.get('posted') for r in mine)} if user['name'] else None
            return self.respond(200, {'profile': profile, 'runs': [{'game': game, 'score': score} for game, score in best.items()], 'streaks': {}}, user)
        if path == '/api/leaderboard':
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            tab = query.get('tab', ['all'])[0]
            try:
                game_filter = int(query.get('game', ['0'])[0])
            except ValueError:
                return self.respond(400, {'error': 'Invalid game'}, user)
            if tab not in ('all', 'week', 'game', 'streak') or game_filter not in GAMES:
                return self.respond(400, {'error': 'Invalid filter'}, user)
            if tab == 'streak':
                return self.respond(200, {'rows': []}, user)
            cutoff = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - 7 * 86400))
            best = {}
            for row in rows:
                if tab == 'game' and int(row.get('game', -1)) != game_filter or tab == 'week' and str(row.get('at', '')) < cutoff:
                    continue
                player = row.get('player')
                if player and (player not in best or int(row['score']) > int(best[player]['score'])):
                    best[player] = row
            result = [{'name': str(r.get('name', 'Player'))[:24], 'company': str(r.get('company', ''))[:40], 'avatar': int(r.get('avatar', 0)), 'game': int(r['game']), 'score': int(r['score']), 'you': r['player'] == user['id']} for r in best.values()]
            result.sort(key=lambda item: item['score'], reverse=True)
            return self.respond(200, {'rows': result[:100]}, user)
        return self.respond(404, {'error': 'Not found'}, user)

    def do_POST(self):
        path = urllib.parse.urlsplit(self.path).path
        user = self.current()
        origin = self.headers.get('Origin', '')
        host = self.headers.get('Host', '')
        if origin != 'https://' + host and not (host.startswith(('localhost:', '127.0.0.1:')) and origin == 'http://' + host):
            return self.respond(403, {'error': 'Origin rejected'}, user)
        if self.headers.get('Content-Type', '').split(';')[0] != 'application/json':
            return self.respond(415, {'error': 'JSON required'}, user)
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 8192:
                raise ValueError()
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError()
            if path == '/api/profile':
                name = safe_text(data.get('name'), 24)
                company = safe_text(data.get('company', ''), 40)
                avatar = data.get('avatar', 0)
                if not name or type(avatar) is not int or avatar not in range(6):
                    raise ValueError()
                user.update(name=name, company=company, avatar=avatar)
                return self.respond(200, {'ok': True}, user)
            if path == '/api/puzzles':
                return self.respond(200, {'ok': True}, user)
            if path == '/api/scores':
                identifier, game, score, at = (data.get(k) for k in ('id', 'game', 'score', 'at'))
                now = int(time.time() * 1000)
                if not user['name'] or not isinstance(identifier, str) or len(identifier) > 80 or len(identifier) < 8 or type(game) is not int or game not in GAMES or type(score) is not int or not 0 <= score <= 100000 or type(at) is not int or not now - 366 * 86400000 <= at <= now + 60000:
                    raise ValueError()
                rows = self.rows()
                if any(r.get('id') == identifier and r.get('player') != user['id'] for r in rows):
                    return self.respond(409, {'error': 'Score identifier already used'}, user)
                posted = any(r.get('player') == user['id'] and r.get('posted') for r in rows)
                row = {'id': identifier, 'player': user['id'], 'name': user['name'], 'company': user['company'], 'avatar': user['avatar'], 'game': game, 'gameName': GAME_NAMES[game], 'score': score, 'at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(at / 1000)), 'posted': posted}
                sheet_request([row])
                return self.respond(200, {'ok': True}, user)
            if path == '/api/share':
                if data.get('posted') is not True:
                    raise ValueError()
                rows = [r for r in self.rows() if r.get('player') == user['id']]
                for row in rows:
                    row['posted'] = True
                if rows:
                    sheet_request(rows)
                return self.respond(200, {'ok': True}, user)
            return self.respond(404, {'error': 'Not found'}, user)
        except (ValueError, TypeError, json.JSONDecodeError):
            return self.respond(400, {'error': 'Invalid request'}, user)
        except Exception:
            return self.respond(503, {'error': 'Sheet temporarily unavailable'}, user)
