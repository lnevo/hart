<?php
// Remote dispatcher invite portal API (wiki/projects/remote-dispatch.md, the home network project's invite contract, schema 1).
declare(strict_types=1);

const SCHEMA = 1;
const WIPE_AFTER_DAYS = 7;
const ADMIN_WINDOW_S = 300;
const RESULT_FIELDS = ['address', 'server_public_key', 'endpoint', 'allowed_ips', 'persistent_keepalive', 'expires', 'layout_address', 'mumble_port'];

function job_ids(): array
{
    $file = __DIR__ . '/jobs.json';
    if (!is_file($file)) {
        fail(500, 'the job list is missing');
    }
    $jobs = json_decode((string) file_get_contents($file), true);
    return is_array($jobs) ? array_column($jobs, 'id') : [];
}

function data_dir(): string
{
    $dir = getenv('HART_REMOTE_DATA') ?: dirname(__DIR__, 2) . '/private/remote';
    if (!is_dir($dir) && !mkdir($dir, 0700, true)) {
        fail(500, 'no data folder');
    }
    return $dir;
}

function config(): array
{
    static $cfg = null;
    if ($cfg === null) {
        $file = data_dir() . '/config.php';
        $cfg = is_file($file) ? require $file : [];
    }
    return $cfg;
}

function db(): PDO
{
    static $pdo = null;
    if ($pdo === null) {
        $pdo = new PDO('sqlite:' . data_dir() . '/portal.sqlite');
        $pdo->setAttribute(PDO::ATTR_ERRMODE, PDO::ERRMODE_EXCEPTION);
        $pdo->setAttribute(PDO::ATTR_DEFAULT_FETCH_MODE, PDO::FETCH_ASSOC);
        $pdo->exec('PRAGMA busy_timeout = 5000');
        $pdo->exec('CREATE TABLE IF NOT EXISTS invites (
            invite_id TEXT PRIMARY KEY, invite_json TEXT NOT NULL, invite_sig TEXT NOT NULL,
            session_date TEXT NOT NULL, invite_expires TEXT NOT NULL, created TEXT NOT NULL,
            state TEXT NOT NULL DEFAULT "open", state_at TEXT)');
        $pdo->exec('CREATE TABLE IF NOT EXISTS admin_seen (sig_hash TEXT PRIMARY KEY, at INTEGER NOT NULL)');
        $pdo->exec('CREATE TABLE IF NOT EXISTS requests (
            request_id TEXT PRIMARY KEY, invite_id TEXT NOT NULL UNIQUE, public_key TEXT NOT NULL,
            claim_hash TEXT NOT NULL, submitted TEXT NOT NULL, status TEXT NOT NULL DEFAULT "pending",
            result_json TEXT, result_at TEXT)');
    }
    return $pdo;
}

function now_iso(): string
{
    return gmdate('Y-m-d\TH:i:s\Z');
}

function reply(int $code, array $body): never
{
    http_response_code($code);
    header('Content-Type: application/json');
    header('Cache-Control: no-store');
    echo json_encode($body, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE);
    exit;
}

function fail(int $code, string $error): never
{
    reply($code, ['ok' => false, 'error' => $error]);
}

function raw_body(): string
{
    static $raw = null;
    if ($raw === null) {
        $read = file_get_contents('php://input', false, null, 0, 16384);
        $raw = $read === false ? '' : $read;
    }
    return $raw;
}

function body(): array
{
    $data = json_decode(raw_body(), true);
    if (!is_array($data)) {
        fail(400, 'body must be a JSON object');
    }
    return $data;
}

function random_id(string $prefix): string
{
    return $prefix . rtrim(strtr(base64_encode(random_bytes(18)), '+/', '-_'), '=');
}

function valid_key(mixed $key): bool
{
    return is_string($key) && strlen($key) === 44 && ($raw = base64_decode($key, true)) !== false && strlen($raw) === 32;
}

function check_invite(mixed $inv): array
{
    if (!is_array($inv)) {
        fail(400, 'invite must be an object');
    }
    $rules = [
        'v' => fn($x) => $x === SCHEMA,
        'invite_id' => fn($x) => is_string($x) && preg_match('/^inv_[A-Za-z0-9_-]{22,60}$/', $x),
        'name' => fn($x) => is_string($x) && preg_match('/^[A-Za-z0-9][A-Za-z0-9 ._-]{0,40}$/', $x),
        'email' => fn($x) => is_string($x) && filter_var($x, FILTER_VALIDATE_EMAIL) !== false,
        'job' => fn($x) => is_string($x) && preg_match('/^[a-z][a-z0-9-]{0,19}$/', $x) && in_array($x, job_ids(), true),
        'session_date' => fn($x) => is_string($x) && preg_match('/^\d{4}-\d{2}-\d{2}$/', $x),
        'invite_expires' => fn($x) => is_string($x) && preg_match('/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/', $x),
        'created' => fn($x) => is_string($x) && preg_match('/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/', $x),
    ];
    foreach ($rules as $field => $ok) {
        if (!array_key_exists($field, $inv) || !$ok($inv[$field])) {
            fail(400, "invite.$field is missing or malformed");
        }
    }
    $hours = (strtotime($inv['invite_expires']) - strtotime($inv['created'])) / 3600;
    if ($hours < 1 || $hours > 48) {
        fail(400, 'invite must expire 1 to 48 hours after it is created');
    }
    if ($inv['session_date'] < gmdate('Y-m-d', time() - 86400)) {
        fail(400, 'session date is in the past');
    }
    return $inv;
}

function find_invite(string $id): array
{
    $st = db()->prepare('SELECT * FROM invites WHERE invite_id = ?');
    $st->execute([$id]);
    $row = $st->fetch();
    if (!$row) {
        fail(404, 'no such invite');
    }
    return $row;
}

function wipe_old_results(): void
{
    $cutoff = gmdate('Y-m-d', time() - WIPE_AFTER_DAYS * 86400);
    db()->prepare('UPDATE requests SET result_json = NULL WHERE result_json IS NOT NULL AND invite_id IN
        (SELECT invite_id FROM invites WHERE session_date < ?)')->execute([$cutoff]);
}

function require_agent(): void
{
    $want = config()['agent_token_sha256'] ?? '';
    $auth = $_SERVER['HTTP_AUTHORIZATION'] ?? '';
    if ($want === '' || !preg_match('/^Bearer (\S+)$/', $auth, $m) || !hash_equals($want, hash('sha256', $m[1]))) {
        fail(401, 'agent token required');
    }
}

function admin_key(): string
{
    $pub = base64_decode((string) (config()['admin_public_key'] ?? ''), true);
    if ($pub === false || strlen($pub) !== SODIUM_CRYPTO_SIGN_PUBLICKEYBYTES) {
        fail(500, 'the portal has no admin key yet');
    }
    return $pub;
}

function verified(string $sig_b64, string $message): bool
{
    $sig = base64_decode($sig_b64, true);
    return $sig !== false && strlen($sig) === SODIUM_CRYPTO_SIGN_BYTES
        && sodium_crypto_sign_verify_detached($sig, $message, admin_key());
}

function require_admin(string $method, string $path): void
{
    $time = $_SERVER['HTTP_X_ADMIN_TIME'] ?? '';
    $nonce = $_SERVER['HTTP_X_ADMIN_NONCE'] ?? '';
    $sig = $_SERVER['HTTP_X_ADMIN_SIG'] ?? '';
    if (!preg_match('/^[A-Za-z0-9_-]{16,64}$/', $nonce)) {
        fail(403, 'admin requests need a nonce');
    }
    if (!ctype_digit($time) || abs(time() - (int) $time) > ADMIN_WINDOW_S) {
        fail(403, 'admin requests must be signed with the current time');
    }
    if (!verified($sig, "$method\n$path\n$time\n$nonce\n" . hash('sha256', raw_body()))) {
        fail(403, 'admin signature does not verify');
    }
    $pdo = db();
    $pdo->prepare('DELETE FROM admin_seen WHERE at < ?')->execute([time() - 2 * ADMIN_WINDOW_S]);
    try {
        $pdo->prepare('INSERT INTO admin_seen (sig_hash, at) VALUES (?, ?)')->execute([hash('sha256', $sig), time()]);
    } catch (PDOException) {
        fail(403, 'admin request already used');
    }
}

function guest_view(array $inv, array $row): array
{
    return ['name' => $inv['name'], 'job' => $inv['job'], 'session_date' => $inv['session_date'],
        'invite_expires' => $inv['invite_expires'], 'state' => $row['state']];
}

function route(string $method, string $path): never
{
    $seg = array_values(array_filter(explode('/', $path), 'strlen'));
    $n = count($seg);
    wipe_old_results();

    if ($n >= 4 && $seg[0] === 'api' && $seg[1] === 'guest' && $seg[2] === 'invite') {
        $row = find_invite($seg[3]);
        $inv = json_decode($row['invite_json'], true);
        if ($n === 4 && $method === 'GET') {
            reply(200, ['ok' => true] + guest_view($inv, $row));
        }
        if ($n === 5 && $seg[4] === 'key' && $method === 'POST') {
            $b = body();
            if ($row['state'] !== 'open') {
                fail(409, 'invite is ' . $row['state']);
            }
            if (time() > strtotime($inv['invite_expires'])) {
                fail(410, 'invite link has expired');
            }
            if (!valid_key($b['public_key'] ?? null) || !is_string($b['claim'] ?? null) || strlen($b['claim']) < 32) {
                fail(400, 'public_key (base64, 32 bytes) and claim are required');
            }
            $pdo = db();
            try {
                $pdo->beginTransaction();
                $used = $pdo->prepare('UPDATE invites SET state = "used", state_at = ? WHERE invite_id = ? AND state = "open"');
                $used->execute([now_iso(), $seg[3]]);
                if ($used->rowCount() !== 1) {
                    $pdo->rollBack();
                    fail(409, 'invite already used');
                }
                $pdo->prepare('INSERT INTO requests (request_id, invite_id, public_key, claim_hash, submitted) VALUES (?, ?, ?, ?, ?)')
                    ->execute([random_id('req_'), $seg[3], $b['public_key'], hash('sha256', $b['claim']), now_iso()]);
                $pdo->commit();
            } catch (PDOException) {
                if ($pdo->inTransaction()) {
                    $pdo->rollBack();
                }
                fail(503, 'the portal is busy; try again');
            }
            reply(200, ['ok' => true, 'status' => 'pending']);
        }
        if ($n === 5 && $seg[4] === 'result' && $method === 'GET') {
            $st = db()->prepare('SELECT * FROM requests WHERE invite_id = ?');
            $st->execute([$seg[3]]);
            $req = $st->fetch();
            $claim = $_SERVER['HTTP_X_CLAIM'] ?? '';
            if (!$req || !hash_equals($req['claim_hash'], hash('sha256', $claim))) {
                fail(403, 'not the browser that sent the key');
            }
            $result = $req['result_json'] ? json_decode($req['result_json'], true) : null;
            reply(200, ['ok' => true, 'status' => $req['status'], 'result' => $result, 'invite_state' => $row['state']]
                + guest_view($inv, $row));
        }
    }

    if ($n >= 3 && $seg[0] === 'api' && $seg[1] === 'admin' && $seg[2] === 'invites') {
        require_admin($method, $path);
        if ($n === 3 && $method === 'POST') {
            $b = body();
            $inv = check_invite($b['invite'] ?? null);
            $sig = $b['invite_sig'] ?? null;
            $canonical = canonical($inv);
            if (!is_string($sig) || !verified($sig, $canonical)) {
                fail(400, 'invite_sig does not verify with the admin key');
            }
            try {
                db()->prepare('INSERT INTO invites (invite_id, invite_json, invite_sig, session_date, invite_expires, created)
                    VALUES (?, ?, ?, ?, ?, ?)')
                    ->execute([$inv['invite_id'], $canonical, $sig, $inv['session_date'], $inv['invite_expires'], $inv['created']]);
            } catch (PDOException) {
                fail(409, 'invite id already exists');
            }
            reply(200, ['ok' => true, 'invite_id' => $inv['invite_id']]);
        }
        if ($n === 3 && $method === 'GET') {
            wipe_old_results();
            $rows = db()->query('SELECT i.invite_json, i.state, i.state_at, r.status, r.submitted, r.result_at,
                json_extract(r.result_json, "$.address") AS address, json_extract(r.result_json, "$.reason") AS reason
                FROM invites i LEFT JOIN requests r ON r.invite_id = i.invite_id ORDER BY i.created DESC LIMIT 200')->fetchAll();
            $out = array_map(fn($r) => json_decode($r['invite_json'], true) + ['state' => $r['state'], 'state_at' => $r['state_at'],
                'request' => $r['status'], 'submitted' => $r['submitted'], 'address' => $r['address'], 'reason' => $r['reason']], $rows);
            reply(200, ['ok' => true, 'invites' => $out]);
        }
        if ($n === 5 && $seg[4] === 'cancel' && $method === 'POST') {
            $st = db()->prepare('UPDATE invites SET state = "cancelled", state_at = ? WHERE invite_id = ? AND state = "open"');
            $st->execute([now_iso(), $seg[3]]);
            $st->rowCount() === 1 ? reply(200, ['ok' => true]) : fail(409, 'only an unused invite can be cancelled');
        }
    }

    if ($n >= 4 && $seg[0] === 'api' && $seg[1] === 'wg' && $seg[2] === 'v1') {
        require_agent();
        if ($n === 4 && $seg[3] === 'requests' && $method === 'GET') {
            $status = $_GET['status'] ?? 'pending';
            $st = db()->prepare('SELECT r.request_id, r.public_key, r.submitted, i.invite_json, i.invite_sig
                FROM requests r JOIN invites i ON i.invite_id = r.invite_id WHERE r.status = ? ORDER BY r.submitted');
            $st->execute([$status]);
            $out = array_map(fn($r) => ['request_id' => $r['request_id'], 'invite' => json_decode($r['invite_json'], true),
                'invite_sig' => $r['invite_sig'], 'public_key' => $r['public_key'], 'submitted' => $r['submitted']], $st->fetchAll());
            reply(200, $out);
        }
        if ($n === 6 && $seg[3] === 'requests' && $seg[5] === 'result' && $method === 'POST') {
            $b = body();
            $status = $b['status'] ?? '';
            if (!in_array($status, ['active', 'rejected'], true)) {
                fail(400, 'status must be active or rejected');
            }
            if ($status === 'active') {
                foreach (RESULT_FIELDS as $field) {
                    if (!isset($b[$field]) || (!is_string($b[$field]) && !is_int($b[$field]))) {
                        fail(400, "active result needs $field");
                    }
                }
            }
            $st = db()->prepare('UPDATE requests SET status = ?, result_json = ?, result_at = ?
                WHERE request_id = ? AND (status = "pending" OR status = ?)');
            $st->execute([$status, json_encode($b, JSON_UNESCAPED_SLASHES), now_iso(), $seg[4], $status]);
            $st->rowCount() === 1 ? reply(200, ['ok' => true]) : fail(409, 'no pending request with that id');
        }
        if ($n === 6 && $seg[3] === 'invites' && $seg[5] === 'state' && $method === 'POST') {
            $b = body();
            if (!in_array($b['status'] ?? '', ['expired', 'revoked'], true)) {
                fail(400, 'status must be expired or revoked');
            }
            find_invite($seg[4]);
            db()->prepare('UPDATE invites SET state = ?, state_at = ? WHERE invite_id = ?')
                ->execute([$b['status'], is_string($b['at'] ?? null) ? $b['at'] : now_iso(), $seg[4]]);
            reply(200, ['ok' => true]);
        }
    }

    fail(404, 'no such endpoint');
}

function canonical(array $inv): string
{
    ksort($inv);
    return json_encode($inv, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE);
}

if (PHP_SAPI !== 'cli') {
    $path = parse_url($_SERVER['REQUEST_URI'] ?? '/', PHP_URL_PATH);
    $path = preg_replace('#^.*?/remote/#', '/', (string) $path);
    route($_SERVER['REQUEST_METHOD'] ?? 'GET', $path);
}
