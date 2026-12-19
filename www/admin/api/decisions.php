<?php
// GM page answers (wiki/projects: the unowned one-off gm-live-answers). Behind the oauth2 sign-in: signed out, nginx
// answers a plain 401 before this runs. POST {id, pick?, note?} (a note alone is a comment), {type: "ticket", id, text}
// or {type: "info", id, text} (the owner asks the asking session for more context); one JSON line is appended to the
// private answers file. GET: the answers of the last 3 days, GM tray and chat (D1219-e550 A).
declare(strict_types=1);

require __DIR__ . '/decisions_lib.php';

const MAX_BODY = 16384;
const MAX_TEXT = 1000;
const TICKET_ID = '/^T\d{4}-[0-9a-f]{6}$/';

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

$method = $_SERVER['REQUEST_METHOD'] ?? '';
if ($method !== 'POST' && $method !== 'GET') {
    header('Allow: GET, POST');
    fail(405, 'GET or POST only');
}
// a browser sends Origin on a same-origin POST, not on a GET; the custom header alone stops a cross-site read
if (header_value('HTTP_X_REQUESTED_WITH') !== 'hart' || ($method === 'POST' && !same_origin())) {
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

$file = data_dir(__DIR__, 3) . '/answers.jsonl';
if ($method === 'GET') {
    reply(200, ['ok' => true, 'answers' => recent_answers(read_lines($file), time())]);
}

$read = file_get_contents('php://input', false, null, 0, MAX_BODY + 1);
$data = $read === false || strlen($read) > MAX_BODY ? null : json_decode($read, true);
if (!is_array($data)) {
    fail(400, 'body must be a JSON object');
}
$type = $data['type'] ?? 'answer';
$id = $data['id'] ?? null;
$by = $email !== '' ? "$user <$email>" : $user;
$at = gmdate('Y-m-d\TH:i:s\Z');

if ($type === 'info') {
    // the owner asks for more context on a waiting decision; the Mac hands it to the asking session as a ticket
    $text = $data['text'] ?? null;
    if (!is_string($id) || !preg_match(DECISION_ID, $id)) {
        fail(400, 'id is not a decision id');
    }
    if (!is_string($text) || clean($text, MAX_TEXT) === '') {
        fail(400, 'an info request needs text');
    }
    if (!isset(waiting_items()[$id])) {
        fail(404, 'that decision is not waiting any more');
    }
    $rec = append_line($file, ['type' => 'info', 'id' => $id, 'text' => clean($text, MAX_TEXT), 'user' => $by, 'at' => $at]);
    reply(200, ['ok' => true, 'id' => $id, 'seq' => $rec['seq'], 'at' => $at]);
}

if ($type === 'ticket') {
    // a free message to the crew, not tied to a decision; the id comes from the page, so a retry is the same ticket
    $text = $data['text'] ?? null;
    if (!is_string($id) || !preg_match(TICKET_ID, $id)) {
        fail(400, 'id is not a ticket id');
    }
    if (!is_string($text) || clean($text, MAX_TEXT) === '') {
        fail(400, 'a ticket needs text');
    }
    $rec = append_line($file, ['type' => 'ticket', 'id' => $id, 'text' => clean($text, MAX_TEXT), 'user' => $by, 'at' => $at]);
    reply(200, ['ok' => true, 'id' => $id, 'seq' => $rec['seq'], 'at' => $at]);
}
if ($type !== 'answer') {
    fail(400, 'unknown type');
}
$pick = $data['pick'] ?? '';
$note = $data['note'] ?? '';
if (!is_string($id) || !preg_match(DECISION_ID, $id)) {
    fail(400, 'id is not a decision id');
}
if (!is_string($note) || !is_string($pick)) {
    fail(400, 'pick and note must be text');
}
$note = clean($note, MAX_TEXT);
if ($pick === '' && $note === '') {
    fail(400, 'send a pick, a note or both');
}
$item = waiting_items()[$id] ?? null;
if ($item === null) {
    fail(404, 'that decision is not waiting any more');
}
$options = array_values($item['options']);
// a note with no pick is a comment: the decision stays open
$index = $pick === '' ? false : stripos(substr(LETTERS, 0, count($options)), $pick);
if ($pick !== '' && (strlen($pick) !== 1 || $index === false)) {
    fail(400, 'pick is not one of the options');
}
// the question and option text go with a pick, so the answer history can show them once the decision has left summary.json
$shown = $index === false ? [] : ['question' => clean((string) ($item['text'] ?? ''), MAX_TEXT), 'option' => clean((string) $options[$index], MAX_TEXT)];
$rec = append_line($file, ['type' => 'answer', 'id' => $id, 'pick' => strtoupper($pick), 'note' => $note] + $shown + ['user' => $by, 'at' => $at]);
reply(200, ['ok' => true, 'id' => $rec['id'], 'pick' => $rec['pick'], 'seq' => $rec['seq'], 'at' => $at]);
