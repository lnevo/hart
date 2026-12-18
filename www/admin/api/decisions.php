<?php
// GM page answers (wiki/projects: the unowned one-off gm-live-answers). Behind the oauth2 sign-in: signed out, nginx
// answers a plain 401 before this runs. POST {id, pick, note?}; one JSON line is appended to the private answers file.
declare(strict_types=1);

require __DIR__ . '/decisions_lib.php';

const MAX_BODY = 4096;
const MAX_NOTE = 500;

function header_value(string $key): string
{
    $v = $_SERVER[$key] ?? '';
    return is_string($v) ? trim($v) : '';
}

function same_origin(): bool
{
    $origin = header_value('HTTP_ORIGIN');
    $host = header_value('HTTP_HOST');
    if ($origin === '' || $host === '') {
        return false;
    }
    $parts = parse_url($origin);
    if (!is_array($parts) || !isset($parts['host'])) {
        return false;
    }
    $theirs = strtolower($parts['host'] . (isset($parts['port']) ? ':' . $parts['port'] : ''));
    return $theirs === strtolower($host);
}

function clean(string $text, int $max): string
{
    $text = trim((string) preg_replace('/[\x00-\x1f\x7f]+/u', ' ', $text));
    return mb_substr($text, 0, $max);
}

if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST') {
    header('Allow: POST');
    fail(405, 'POST only');
}
if (header_value('HTTP_X_REQUESTED_WITH') !== 'hart' || !same_origin()) {
    fail(403, 'not from the GM page');
}
// nginx sets these from the sign-in; a browser header of the same name never reaches here
$user = clean(header_value('HTTP_X_ADMIN_USER'), 80);
$email = clean(header_value('HTTP_X_ADMIN_EMAIL'), 120);
if ($user === '') {
    fail(401, 'sign in again');
}
$groups = preg_split('/[\s,]+/', header_value('HTTP_X_ADMIN_GROUPS')) ?: [];
if (!in_array('admins', $groups, true)) {
    fail(403, 'admins only');
}

$read = file_get_contents('php://input', false, null, 0, MAX_BODY + 1);
$data = $read === false || strlen($read) > MAX_BODY ? null : json_decode($read, true);
if (!is_array($data)) {
    fail(400, 'body must be a JSON object');
}
$id = $data['id'] ?? null;
$pick = $data['pick'] ?? null;
$note = $data['note'] ?? '';
if (!is_string($id) || !preg_match(DECISION_ID, $id)) {
    fail(400, 'id is not a decision id');
}
if (!is_string($note)) {
    fail(400, 'note must be text');
}
$waiting = waiting_options();
if (!isset($waiting[$id])) {
    fail(404, 'that decision is not waiting any more');
}
if (!is_string($pick) || strlen($pick) !== 1 || stripos(substr(LETTERS, 0, $waiting[$id]), $pick) === false) {
    fail(400, 'pick is not one of the options');
}

$rec = append_line(data_dir(__DIR__, 3) . '/answers.jsonl', [
    'id' => $id,
    'pick' => strtoupper($pick),
    'note' => clean($note, MAX_NOTE),
    'user' => $email !== '' ? "$user <$email>" : $user,
    'at' => gmdate('Y-m-d\TH:i:s\Z'),
]);
reply(200, ['ok' => true, 'id' => $rec['id'], 'pick' => $rec['pick'], 'seq' => $rec['seq'], 'at' => $rec['at']]);
