<?php
declare(strict_types=1);

header('Content-Type: text/html; charset=UTF-8');
header('Cache-Control: no-store');
header('X-Content-Type-Options: nosniff');
header('X-Frame-Options: DENY');
header('Referrer-Policy: no-referrer');
header('Permissions-Policy: geolocation=(), camera=(), microphone=()');
header("Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; base-uri 'none'; form-action 'none'");

function e($value): string
{
    return htmlspecialchars((string)$value, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
}

function fa_number($value, int $decimals = 0): string
{
    if (!is_numeric($value)) {
        return '—';
    }
    $text = number_format((float)$value, $decimals, '.', ',');
    return strtr($text, [
        '0' => '۰', '1' => '۱', '2' => '۲', '3' => '۳', '4' => '۴',
        '5' => '۵', '6' => '۶', '7' => '۷', '8' => '۸', '9' => '۹',
        '.' => '٫', ',' => '٬', '-' => '−',
    ]);
}

function usd_decimals(float $value): int
{
    $abs = abs($value);
    if ($abs >= 1000) {
        return 0;
    }
    if ($abs >= 1) {
        return 2;
    }
    if ($abs >= 0.01) {
        return 4;
    }
    return 8;
}

function fmt_usd(float $value): string
{
    return fa_number($value, usd_decimals($value));
}

function load_payload(): array
{
    $path = __DIR__ . '/bazarban-market-data.json';
    if (!is_file($path) || !is_readable($path)) {
        return [];
    }
    $raw = @file_get_contents($path, false, null, 0, 2097152);
    if ($raw === false) {
        return [];
    }
    $data = json_decode($raw, true);
    if (!is_array($data) || ($data['success'] ?? false) !== true) {
        return [];
    }
    return $data;
}

function trend(float $value): string
{
    if ($value > 0) {
        return '<span class="trend up">▲ ' . fa_number($value, 2) . '٪</span>';
    }
    if ($value < 0) {
        return '<span class="trend down">▼ ' . fa_number(abs($value), 2) . '٪</span>';
    }
    return '<span class="trend flat">● ' . fa_number($value, 2) . '٪</span>';
}

function card(string $title, string $value, string $unit, float $change): string
{
    return '<article class="card">'
        . '<div class="card-title">' . e($title) . '</div>'
        . '<div class="card-value">' . e($value) . ' <small>' . e($unit) . '</small></div>'
        . '<div class="card-change">' . trend($change) . '</div>'
        . '</article>';
}

function is_usd_key(string $key): bool
{
    return in_array($key, ['ons', 'oil', 'oil_brent'], true);
}

function tehran_cards(array $section, $limit = null): string
{
    $rows = $section['data'] ?? [];
    if (!is_array($rows)) {
        return '<p class="empty">داده‌ای در دسترس نیست</p>';
    }
    $order = [
        'price_dollar_rl', 'geram18', 'sekee', 'price_eur', 'price_aed', 'ons',
        'price_try', 'price_tether', 'mesghal', 'gerami', 'nim', 'rob', 'sekeb',
    ];
    $html = '';
    $count = 0;
    foreach ($order as $key) {
        if (!isset($rows[$key]) || !is_array($rows[$key])) {
            continue;
        }
        if ($limit !== null && $count >= $limit) {
            break;
        }
        $row = $rows[$key];
        $isUsd = is_usd_key($key);
        $html .= card(
            (string)($row['title'] ?? $key),
            $isUsd ? fmt_usd((float)($row['price'] ?? 0)) : fa_number($row['price'] ?? 0, 0),
            $isUsd ? 'دلار' : 'تومان',
            (float)($row['change_percent'] ?? 0)
        );
        $count++;
    }
    if ($html === '' && $rows !== []) {
        foreach ($rows as $key => $row) {
            if (!is_array($row)) {
                continue;
            }
            $isUsd = is_usd_key((string)$key);
            $html .= card(
                (string)($row['title'] ?? $key),
                $isUsd ? fmt_usd((float)($row['price'] ?? 0)) : fa_number($row['price'] ?? 0, 0),
                $isUsd ? 'دلار' : 'تومان',
                (float)($row['change_percent'] ?? 0)
            );
        }
    }
    return $html !== '' ? $html : '<p class="empty">داده‌ای در دسترس نیست</p>';
}

function crypto_items(array $section): array
{
    $rows = $section['data'] ?? [];
    if (!is_array($rows)) {
        return [];
    }
    $out = [];
    if (isset($rows[0]) && is_array($rows[0])) {
        foreach ($rows as $row) {
            if (!is_array($row)) {
                continue;
            }
            if (isset($row['symbol'])) {
                $out[] = [
                    'symbol' => (string)$row['symbol'],
                    'name_fa' => (string)($row['name_fa'] ?? $row['symbol']),
                    'name_en' => (string)($row['name_en'] ?? ''),
                    'type' => (string)($row['type'] ?? 'crypto'),
                    'price_toman' => (float)($row['price_toman'] ?? 0),
                    'price_usd' => (float)($row['price_usd'] ?? 0),
                    'change_toman' => (float)($row['change_toman'] ?? 0),
                    'change_usd' => (float)($row['change_usd'] ?? 0),
                ];
            } else {
                $out[] = [
                    'symbol' => (string)($row[0] ?? ''),
                    'name_fa' => (string)($row[1] ?? ($row[0] ?? '')),
                    'name_en' => (string)($row[2] ?? ''),
                    'type' => (string)($row[4] ?? 'crypto'),
                    'price_toman' => (float)($row[5] ?? 0),
                    'price_usd' => (float)($row[6] ?? 0),
                    'change_toman' => (float)($row[7] ?? 0),
                    'change_usd' => (float)($row[8] ?? 0),
                ];
            }
        }
        return $out;
    }
    foreach ($rows as $symbol => $row) {
        if (!is_array($row)) {
            continue;
        }
        $out[] = [
            'symbol' => (string)$symbol,
            'name_fa' => (string)($row['name_fa'] ?? $row['name'] ?? $symbol),
            'name_en' => (string)($row['name_en'] ?? ''),
            'type' => (string)($row['type'] ?? 'crypto'),
            'price_toman' => (float)($row['price_toman'] ?? 0),
            'price_usd' => (float)($row['price_usd'] ?? $row['price'] ?? 0),
            'change_toman' => (float)($row['change_toman'] ?? 0),
            'change_usd' => (float)($row['change_usd'] ?? $row['change_percent_24h'] ?? 0),
        ];
    }
    return $out;
}

function crypto_cards(array $section, $limit = null): string
{
    $items = crypto_items($section);
    if ($items === []) {
        return '<p class="empty">داده‌ای در دسترس نیست</p>';
    }
    $html = '';
    $count = 0;
    foreach ($items as $item) {
        if ($limit !== null && $count >= $limit) {
            break;
        }
        $symbol = (string)$item['symbol'];
        $name = (string)$item['name_fa'];
        $title = $name !== '' ? $name . ' / ' . $symbol : $symbol;
        $value = '$' . fmt_usd((float)$item['price_usd']);
        $html .= card($title, $value, 'دلار', (float)$item['change_usd']);
        if ((float)$item['price_toman'] > 0) {
            $html .= card($title, fa_number($item['price_toman'], 0), 'تومان', (float)$item['change_toman']);
        }
        $count++;
    }
    return $html !== '' ? $html : '<p class="empty">داده‌ای در دسترس نیست</p>';
}

function crypto_table(array $section): string
{
    $items = crypto_items($section);
    if ($items === []) {
        return '<p class="empty">داده‌ای در دسترس نیست</p>';
    }
    $html = '<div class="table-wrap"><table>'
        . '<thead><tr><th>نماد</th><th>نام</th><th>قیمت دلاری</th><th>تغییر دلاری</th><th>قیمت تومانی</th><th>تغییر تومانی</th></tr></thead><tbody>';
    foreach ($items as $item) {
        $html .= '<tr>'
            . '<td class="symbol">' . e($item['symbol']) . '</td>'
            . '<td>' . e($item['name_fa']) . '</td>'
            . '<td class="num">$' . fmt_usd((float)$item['price_usd']) . '</td>'
            . '<td>' . trend((float)$item['change_usd']) . '</td>'
            . '<td class="num">' . fa_number($item['price_toman'], 0) . '</td>'
            . '<td>' . trend((float)$item['change_toman']) . '</td>'
            . '</tr>';
    }
    $html .= '</tbody></table></div>';
    return $html;
}

function forex_cards(array $section, $limit = null): string
{
    $rows = $section['data'] ?? [];
    if (!is_array($rows)) {
        return '<p class="empty">داده‌ای در دسترس نیست</p>';
    }
    $html = '';
    $count = 0;
    foreach ($rows as $key => $row) {
        if (!is_array($row)) {
            continue;
        }
        if ($limit !== null && $count >= $limit) {
            break;
        }
        $html .= card(
            (string)($row['name_fa'] ?? $key),
            fa_number($row['rate'] ?? 0, 4),
            '',
            (float)($row['change_percent_24h'] ?? 0)
        );
        $count++;
    }
    return $html !== '' ? $html : '<p class="empty">داده‌ای در دسترس نیست</p>';
}

function analysis_card(array $item): string
{
    $type = (string)($item['type'] ?? '');
    $typeClass = $type === 'BULLISH' ? 'up' : ($type === 'BEARISH' ? 'down' : 'flat');
    $typeFa = $type === 'BULLISH' ? 'صعودی' : ($type === 'BEARISH' ? 'نزولی' : 'خنثی');
    $confidence = (float)($item['confidence'] ?? 0);
    $reasons = $item['reasons'] ?? [];
    $card = '<article class="analysis">'
        . '<div class="analysis-head"><span class="asset">' . e($item['asset'] ?? '') . '</span>'
        . '<span class="pill ' . $typeClass . '">' . e($typeFa) . '</span></div>'
        . '<div class="analysis-title">' . e($item['title'] ?? '') . '</div>';
    if (is_array($reasons) && $reasons !== []) {
        $card .= '<ul class="reasons">';
        foreach ($reasons as $reason) {
            $card .= '<li>' . e($reason) . '</li>';
        }
        $card .= '</ul>';
    }
    if (!empty($item['prediction'])) {
        $card .= '<div class="prediction">' . e($item['prediction']) . '</div>';
    }
    $card .= '<div class="confidence"><span>اعتماد</span><span class="bar"><i style="width:' . max(0, min(100, $confidence)) . '%"></i></span><b>' . fa_number($confidence, 0) . '٪</b></div>'
        . '</article>';
    return $card;
}

function smart_overview(array $smart): string
{
    $overview = trim((string)($smart['overview'] ?? ''));
    $sentiment = $smart['sentiment'] ?? [];
    $label = (string)($sentiment['label'] ?? 'neutral');
    $score = (float)($sentiment['score'] ?? 0);
    $labelFa = $label === 'bullish' ? 'صعودی' : ($label === 'bearish' ? 'نزولی' : 'خنثی');
    $class = $label === 'bullish' ? 'up' : ($label === 'bearish' ? 'down' : 'flat');
    $html = '<div class="smart-overview">';
    if ($overview !== '') {
        $html .= '<p>' . nl2br(e($overview)) . '</p>';
    } else {
        $html .= '<p class="empty">تحلیل هوشمندی برای نمایش موجود نیست.</p>';
    }
    $html .= '<div class="smart-meta">حس کلی بازار: <span class="' . $class . '">' . e($labelFa) . '</span>'
        . ' <span class="dot">•</span> امتیاز: ' . fa_number($score, 2)
        . ' <span class="dot">•</span> آخرین بروزرسانی: ' . e($smart['updated_at'] ?? '—')
        . '</div></div>';
    return $html;
}

function smart_analyses(array $smart): string
{
    $signals = $smart['signals'] ?? [];
    if (!is_array($signals) || $signals === []) {
        return '<p class="empty">تحلیل اختصاصی برای نمایش موجود نیست.</p>';
    }
    $cards = [];
    foreach ($signals as $item) {
        if (!is_array($item)) {
            continue;
        }
        $cards[] = analysis_card($item);
    }
    return $cards !== [] ? '<div class="analysis-grid">' . implode('', $cards) . '</div>' : '<p class="empty">تحلیل اختصاصی برای نمایش موجود نیست.</p>';
}

function home_summary(array $smart): string
{
    $overview = trim((string)($smart['overview'] ?? ''));
    if ($overview === '') {
        return '<p class="empty">خلاصه‌ای برای نمایش موجود نیست.</p>';
    }
    $paras = preg_split('/\R{2,}/u', $overview);
    if (!is_array($paras) || $paras === []) {
        $paras = [$overview];
    }
    $paras = array_values(array_filter(array_map('trim', $paras), function ($p) {
        return $p !== '';
    }));
    if ($paras === []) {
        $paras = [$overview];
    }
    return '<p>' . nl2br(e(implode("\n\n", array_slice($paras, 0, 4)))) . '</p>';
}

function home_signals(array $smart): string
{
    $signals = $smart['signals'] ?? [];
    if (!is_array($signals) || $signals === []) {
        return '<p class="empty">تحلیلی برای نمایش موجود نیست.</p>';
    }
    $html = '<div class="mini-grid">';
    $count = 0;
    foreach ($signals as $item) {
        if (!is_array($item) || $count >= 3) {
            break;
        }
        $type = (string)($item['type'] ?? '');
        $typeClass = $type === 'BULLISH' ? 'up' : ($type === 'BEARISH' ? 'down' : 'flat');
        $typeFa = $type === 'BULLISH' ? 'صعودی' : ($type === 'BEARISH' ? 'نزولی' : 'خنثی');
        $html .= '<div class="mini-signal"><div class="mini-head"><b>' . e($item['asset'] ?? '') . '</b><span class="pill ' . $typeClass . '">' . e($typeFa) . '</span></div>'
            . '<div>' . e($item['title'] ?? '') . '</div></div>';
        $count++;
    }
    $html .= '</div>';
    return $html;
}

function page_note(string $tab): string
{
    $notes = [
        'home' => 'خلاصه وضعیت بازار و مهم‌ترین خبرهای فاندامنتال',
        'smart' => 'تحلیل کلی بازار و تحلیل اختصاصی نمادها',
        'tehran' => 'نرخ ارز، طلا و سکه بازار آزاد تهران',
        'crypto' => 'قیمت تومانی و دلاری ارزهای دیجیتال',
        'forex' => 'نرخ جفت‌ارزهای مهم جهانی',
        'vip' => 'دسترسی به سیگنال‌ها و امکانات ویژه بازاربان',
        'download' => 'نسخه اندروید بازاربان',
        'about' => 'درباره بازاربان و مسیر پیش‌رو',
        'contact' => 'راه‌های ارتباط با بازاربان',
    ];
    return $notes[$tab] ?? '';
}

$payload = load_payload();
$tehran = $payload['tehran'] ?? [];
$crypto = $payload['crypto'] ?? [];
$forex = $payload['forex'] ?? [];
$smart = $payload['smart'] ?? [];
$online = !empty($tehran['data']) || !empty($crypto['data']) || !empty($forex['data']);

$tabs = [
    'home' => 'خانه',
    'smart' => 'هشدار هوشمند',
    'tehran' => 'تابلو قیمت بازار تهران',
    'crypto' => 'ارزهای دیجیتال',
    'forex' => 'فارکس',
    'vip' => 'اشتراک ویژه بازاربان',
    'download' => 'دانلود اپلیکیشن',
    'about' => 'درباره ما',
    'contact' => 'تماس با ما',
];
$tab = isset($_GET['tab']) ? (string)$_GET['tab'] : 'home';
if (!isset($tabs[$tab])) {
    $tab = 'home';
}
?>
<!doctype html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="120">
<title><?php echo e($tabs[$tab]); ?> | بازاربان</title>
<link rel="icon" type="image/png" href="favicon.png">
<link rel="apple-touch-icon" href="favicon.png">
<style>
:root{--bg:#07131f;--panel:#0f2033;--panel2:#142b42;--text:#eaf2fb;--muted:#91a6bd;--gold:#f5b942;--green:#30d18b;--red:#ff6b6b;--line:rgba(255,255,255,.08)}
*{box-sizing:border-box}
body{margin:0;background:radial-gradient(circle at 15% 0%,#173a58 0,transparent 42%),var(--bg);color:var(--text);font-family:Tahoma,Arial,sans-serif;line-height:1.7;min-height:100vh}
main{max-width:1180px;margin:auto;padding:28px 18px 54px}
header.site-header{position:relative;overflow:hidden;display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:18px;margin-bottom:24px;padding:20px 22px;border:1px solid rgba(245,185,66,.24);border-radius:24px;background:radial-gradient(circle at 88% 12%,rgba(245,185,66,.24),transparent 34%),linear-gradient(135deg,#102943,#0b1726 65%);box-shadow:0 18px 55px rgba(0,0,0,.3)}
.site-banner{width:100%;height:auto;display:block;border-radius:18px;margin-bottom:14px;box-shadow:0 10px 28px rgba(0,0,0,.22)}
header.site-header:after{content:"";position:absolute;left:-55px;bottom:-95px;width:230px;height:230px;border-radius:50%;background:radial-gradient(circle,rgba(48,209,139,.19),transparent 66%);pointer-events:none}
.brand-wrap{position:relative;display:flex;align-items:center;gap:14px}
.logo{width:55px;height:55px;border-radius:17px;display:block;object-fit:cover;box-shadow:0 9px 26px rgba(245,185,66,.25)}
.brand{font-size:30px;font-weight:700;color:var(--gold);letter-spacing:-.5px;line-height:1.3}
.sub{color:var(--muted);font-size:13px;margin-top:2px}
.header-meta{position:relative;display:flex;flex-direction:column;align-items:flex-end;gap:8px}
.status{display:inline-flex;align-items:center;gap:8px;background:rgba(15,32,51,.72);border:1px solid var(--line);border-radius:999px;padding:8px 16px;font-size:13px;backdrop-filter:blur(8px)}
.status.on{color:var(--green)}.status.off{color:var(--red)}
.live-dot{width:8px;height:8px;border-radius:50%;background:currentColor;box-shadow:0 0 0 0 currentColor;animation:pulse 2s infinite}
.header-time{color:var(--muted);font-size:12px}
@keyframes pulse{0%{box-shadow:0 0 0 0 rgba(48,209,139,.55)}70%{box-shadow:0 0 0 8px rgba(48,209,139,0)}100%{box-shadow:0 0 0 0 rgba(48,209,139,0)}}
.site-nav{position:relative;z-index:2;flex-basis:100%;display:flex;gap:6px;overflow-x:auto;padding:6px 2px 2px;border-top:1px solid rgba(255,255,255,.08);scrollbar-width:none}
.site-nav::-webkit-scrollbar{display:none}
.site-nav a{white-space:nowrap;color:var(--muted);text-decoration:none;font-size:12.5px;padding:8px 12px;border-radius:999px;border:1px solid transparent;transition:.2s}
.site-nav a:hover{color:var(--text);border-color:rgba(255,255,255,.14)}
.site-nav a.active{color:#07131f;background:var(--gold);border-color:var(--gold);font-weight:700}
section{margin-top:28px}
h1{font-size:24px;margin:0 0 6px}
h2{font-size:19px;margin:0 0 14px;padding-bottom:10px;border-bottom:2px solid var(--gold);display:inline-block}
h3{font-size:15px;margin:18px 0 10px;color:var(--gold)}
.page-head{padding:6px 2px 2px}
.page-head p{color:var(--muted);margin:0;font-size:13px}
.lead{color:var(--muted);font-size:13px;margin:0 0 14px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:14px}
.card{background:linear-gradient(145deg,var(--panel2),var(--panel));border:1px solid var(--line);border-radius:16px;padding:15px;box-shadow:0 10px 30px rgba(0,0,0,.22)}
.card-title{color:var(--muted);font-size:12.5px;margin-bottom:8px}
.card-value{font-size:20px;font-weight:700;direction:ltr;text-align:right}
.card-value small{font-size:11px;color:var(--muted);direction:rtl;display:inline-block}
.card-change{margin-top:8px;font-size:12.5px}
.trend{font-weight:700}.up{color:var(--green)}.down{color:var(--red)}.flat{color:var(--muted)}
.meta{color:var(--muted);font-size:12px;margin-top:8px}
.empty,.error{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px;color:var(--muted)}
.error{color:var(--red)}
.smart-overview{background:linear-gradient(145deg,rgba(245,185,66,.12),var(--panel));border:1px solid rgba(245,185,66,.28);border-radius:18px;padding:18px;margin-bottom:16px}
.smart-overview p{margin:0 0 13px}
.smart-meta{color:var(--muted);font-size:12.5px}
.smart-meta .up{color:var(--green)}.smart-meta .down{color:var(--red)}.smart-meta .flat{color:var(--muted)}
.dot{opacity:.45;padding:0 4px}
.analysis-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));gap:14px}
.analysis{background:linear-gradient(145deg,var(--panel2),var(--panel));border:1px solid var(--line);border-radius:16px;padding:15px}
.analysis-head{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:8px}
.asset{color:var(--gold);font-weight:700;font-size:14px}
.pill{border-radius:999px;padding:2px 9px;font-size:11px;border:1px solid currentColor;white-space:nowrap}
.pill.up{color:var(--green)}.pill.down{color:var(--red)}.pill.flat{color:var(--muted)}
.analysis-title{font-size:14.5px;font-weight:700;margin-bottom:8px}
.reasons{margin:0 0 10px;padding:0 18px 0 0;color:var(--muted);font-size:12px}
.reasons li{margin-bottom:3px}
.prediction{border-right:3px solid var(--gold);padding-right:9px;color:var(--text);font-size:12.5px;margin-bottom:12px}
.confidence{display:flex;align-items:center;gap:8px;font-size:12px;color:var(--muted)}
.bar{flex:1;height:6px;background:rgba(255,255,255,.09);border-radius:999px;overflow:hidden}
.bar i{display:block;height:100%;background:linear-gradient(90deg,var(--gold),var(--green));border-radius:999px}
.confidence b{color:var(--text);font-weight:700}
.mini-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px;margin-top:14px}
.mini-signal{background:rgba(255,255,255,.04);border:1px solid var(--line);border-radius:12px;padding:11px 12px;font-size:12.5px;color:var(--muted)}
.mini-head{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:4px;color:var(--text)}
.button{display:inline-flex;align-items:center;justify-content:center;gap:8px;margin-top:14px;padding:10px 16px;border-radius:12px;background:var(--gold);color:#07131f;text-decoration:none;font-weight:700;font-size:13px}
.button.secondary{background:transparent;color:var(--gold);border:1px solid rgba(245,185,66,.45)}
.table-wrap{overflow-x:auto;border:1px solid var(--line);border-radius:16px;background:var(--panel)}
table{width:100%;border-collapse:collapse;min-width:720px;font-size:12.5px}
th,td{padding:10px 12px;text-align:right;border-bottom:1px solid var(--line);white-space:nowrap}
th{background:var(--panel2);color:var(--muted);font-weight:700;font-size:12px}
tbody tr:last-child td{border-bottom:0}
tbody tr:hover{background:rgba(255,255,255,.03)}
td.num{direction:ltr;text-align:left;font-weight:700}
td.symbol{color:var(--gold);font-weight:700;direction:ltr;text-align:left}
.benefits{margin:0;padding:0 18px 0 0;color:var(--muted);font-size:13px}
.benefits li{margin-bottom:7px}
.plans{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:14px;margin-top:8px}
.plan{background:linear-gradient(145deg,var(--panel2),var(--panel));border:1px solid rgba(245,185,66,.28);border-radius:16px;padding:18px;text-align:center}
.plan-name{color:var(--gold);font-weight:700;font-size:15px}
.plan-price{font-size:21px;font-weight:700;margin-top:6px}
.plan-price small{font-size:11px;color:var(--muted)}
.note{background:rgba(245,185,66,.08);border:1px solid rgba(245,185,66,.25);border-radius:14px;padding:12px 14px;color:var(--muted);font-size:12.5px;margin-top:16px}
.store-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px;margin-top:14px}
.store-btn{display:flex;align-items:center;gap:10px;padding:14px 16px;border-radius:14px;border:1px solid var(--line);background:var(--panel);color:var(--muted);font-size:13px;font-weight:700}
.store-btn svg{width:24px;height:24px;flex:none}
.store-btn.disabled{opacity:.55;cursor:not-allowed}
.contact-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}
.contact-card{display:flex;align-items:center;gap:12px;background:linear-gradient(145deg,var(--panel2),var(--panel));border:1px solid var(--line);border-radius:16px;padding:15px;text-decoration:none;color:var(--text)}
.contact-card:hover{border-color:rgba(245,185,66,.45)}
.contact-card svg{width:28px;height:28px;flex:none;color:var(--gold)}
.contact-card small{display:block;color:var(--muted);font-size:11.5px;direction:ltr;text-align:right}
.about-box{background:linear-gradient(145deg,rgba(48,209,139,.08),var(--panel));border:1px solid var(--line);border-radius:18px;padding:18px}
.about-box p{margin:0 0 12px;color:var(--muted);font-size:13px}
.about-box p:last-child{margin-bottom:0}
footer{margin-top:38px;color:var(--muted);font-size:12px;text-align:center}
@media(max-width:600px){main{padding:18px 12px 40px}.brand{font-size:24px}.card-value{font-size:18px}header.site-header{padding:16px}.header-meta{align-items:flex-start}.logo{width:48px;height:48px}.site-nav a{font-size:12px;padding:7px 10px}h1{font-size:20px}}
</style>
</head>
<body>
<main>
<header class="site-header">
<img class="site-banner" src="header.jpg" alt="بازاربان">
<div class="brand-wrap">
<img class="logo" src="favicon.png" alt="لوگو بازاربان">
<div>
<div class="brand">بازاربان</div>
<div class="sub">رصد هوشمند بازارها</div>
</div>
</div>
<div class="header-meta">
<div class="status <?php echo $online ? 'on' : 'off'; ?>">
<span class="live-dot"></span>
<?php echo $online ? 'داده‌ها به‌روز هستند' : 'داده محلی در دسترس نیست'; ?>
</div>
<div class="header-time">آخرین دریافت: <?php echo e($payload['generated_at'] ?? '—'); ?></div>
</div>
<nav class="site-nav" aria-label="بخش‌های سایت">
<?php foreach ($tabs as $key => $label): ?>
<a href="?tab=<?php echo e($key); ?>" class="<?php echo $tab === $key ? 'active' : ''; ?>"<?php echo $tab === $key ? ' aria-current="page"' : ''; ?>><?php echo e($label); ?></a>
<?php endforeach; ?>
</nav>
</header>

<?php if (!$online): ?>
<p class="error">فایل دادهٔ محلی هنوز ساخته نشده یا از سرور بازاربان به‌روزرسانی نشده است. این صفحه هر ۱۲۰ ثانیه دوباره بررسی می‌کند.</p>
<?php endif; ?>

<?php if ($tab !== 'home'): ?>
<div class="page-head">
<h1><?php echo e($tabs[$tab]); ?></h1>
<p><?php echo e(page_note($tab)); ?></p>
</div>
<?php endif; ?>

<?php if ($tab === 'home'): ?>
<section>
<h2>خلاصه وضعیت بازار</h2>
<div class="smart-overview">
<?php echo home_summary($smart); ?>
<div class="smart-meta">آخرین بروزرسانی تحلیل: <?php echo e($smart['updated_at'] ?? '—'); ?></div>
<a class="button" href="?tab=smart">مشاهده تحلیل کامل</a>
</div>
<h3>سیگنال‌های کلیدی</h3>
<?php echo home_signals($smart); ?>
</section>

<section>
<h2>تابلو مهم بازار</h2>
<h3>بازار تهران</h3>
<div class="grid"><?php echo tehran_cards($tehran, 6); ?></div>
<div class="meta">آخرین بروزرسانی سرور: <?php echo e($tehran['updated_at'] ?? '—'); ?></div>
<div style="margin-top:10px"><a class="button secondary" href="?tab=tehran">مشاهده تابلو کامل تهران</a></div>
</section>

<section>
<h2>ارزهای دیجیتال و فارکس</h2>
<h3>ارزهای دیجیتال</h3>
<div class="grid"><?php echo crypto_cards($crypto, 6); ?></div>
<div class="meta">منبع: <?php echo e($crypto['source'] ?? '—'); ?> | آخرین بروزرسانی: <?php echo e($crypto['updated_at'] ?? '—'); ?></div>
<div style="margin-top:10px"><a class="button secondary" href="?tab=crypto">مشاهده همه ارزهای دیجیتال</a></div>
<h3>فارکس</h3>
<div class="grid"><?php echo forex_cards($forex, 6); ?></div>
<div class="meta">منبع: <?php echo e($forex['source'] ?? '—'); ?> | آخرین بروزرسانی: <?php echo e($forex['updated_at'] ?? '—'); ?></div>
</section>

<?php elseif ($tab === 'smart'): ?>
<section>
<h2>تحلیل کلی بازار</h2>
<?php echo smart_overview($smart); ?>
</section>
<section>
<h2>تحلیل اختصاصی نمادها</h2>
<?php echo smart_analyses($smart); ?>
</section>

<?php elseif ($tab === 'tehran'): ?>
<section>
<h2>تابلو قیمت بازار تهران</h2>
<p class="lead">قیمت‌ها به تومان و اونس طلا به دلار نمایش داده می‌شوند.</p>
<div class="grid"><?php echo tehran_cards($tehran); ?></div>
<div class="meta">منبع: <?php echo e($tehran['source'] ?? '—'); ?> | آخرین بروزرسانی: <?php echo e($tehran['updated_at'] ?? '—'); ?></div>
</section>

<?php elseif ($tab === 'crypto'): ?>
<section>
<h2>تابلو ارزهای دیجیتال</h2>
<p class="lead">قیمت تومانی و دلاری همراه با درصد تغییر.</p>
<?php echo crypto_table($crypto); ?>
<div class="meta">منبع: <?php echo e($crypto['source'] ?? '—'); ?> | آخرین بروزرسانی: <?php echo e($crypto['updated_at'] ?? '—'); ?></div>
</section>

<?php elseif ($tab === 'forex'): ?>
<section>
<h2>تابلو فارکس</h2>
<p class="lead">نرخ جفت‌ارزهای مهم جهانی و فلزات.</p>
<div class="grid"><?php echo forex_cards($forex); ?></div>
<div class="meta">منبع: <?php echo e($forex['source'] ?? '—'); ?> | آخرین بروزرسانی: <?php echo e($forex['updated_at'] ?? '—'); ?></div>
</section>

<?php elseif ($tab === 'vip'): ?>
<section>
<h2>اشتراک ویژه بازاربان</h2>
<div class="about-box">
<p>با اشتراک ویژه، به بخش‌های تخصصی بازاربان دسترسی پیدا می‌کنید.</p>
<ul class="benefits">
<li>سیگنال خرید و فروش بازار تهران، ارز دیجیتال و فارکس</li>
<li>هشدارهای لحظه‌ای ورود، حد سود و حد ضرر</li>
<li>تحلیل هوشمند اختصاصی و پایش مداوم بازار</li>
<li>دسترسی به ربات ترید در نسخه‌های آینده</li>
<li>به‌روزرسانی و پشتیبانی مداوم</li>
</ul>
</div>
<h3>پلن‌های اشتراک</h3>
<div class="plans">
<div class="plan"><div class="plan-name">۱ ماهه</div><div class="plan-price"><?php echo fa_number(490000, 0); ?> <small>تومان</small></div></div>
<div class="plan"><div class="plan-name">۳ ماهه</div><div class="plan-price"><?php echo fa_number(990000, 0); ?> <small>تومان</small></div></div>
<div class="plan"><div class="plan-name">۶ ماهه</div><div class="plan-price"><?php echo fa_number(1490000, 0); ?> <small>تومان</small></div></div>
<div class="plan"><div class="plan-name">۱۲ ماهه</div><div class="plan-price"><?php echo fa_number(2490000, 0); ?> <small>تومان</small></div></div>
</div>
<div class="note">خرید، تمدید و مدیریت اشتراک از داخل اپلیکیشن بازاربان انجام می‌شود.</div>
</section>

<?php elseif ($tab === 'download'): ?>
<section>
<h2>دانلود اپلیکیشن بازاربان</h2>
<div class="about-box">
<p>نسخه اندروید بازاربان با نسخه <?php echo e('1.25.56'); ?> آماده استفاده است. نسخه‌های بعدی و پلتفرم‌های دیگر در آینده منتشر می‌شوند.</p>
<p>بعد از انتشار، لینک دانلود مستقیم و فروشگاه‌های ایرانی در همین بخش فعال می‌شوند.</p>
</div>
<div class="store-grid">
<div class="store-btn disabled" aria-disabled="true">
<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M12 3v12m0 0 4-4m-4 4-4-4"/><path d="M5 17v2a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-2"/></svg>
<span>دانلود مستقیم<br><small>به‌زودی</small></span>
</div>
<div class="store-btn disabled" aria-disabled="true">
<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 7h16l-1.5 12h-13L4 7Z"/><path d="M8 7a4 4 0 0 1 8 0"/></svg>
<span>کافه بازار<br><small>به‌زودی</small></span>
</div>
<div class="store-btn disabled" aria-disabled="true">
<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M5 4h14v16H5z"/><path d="M9 8h6M9 12h6M9 16h4"/></svg>
<span>مایکت<br><small>به‌زودی</small></span>
</div>
</div>
</section>

<?php elseif ($tab === 'about'): ?>
<section>
<h2>درباره بازاربان</h2>
<div class="about-box">
<p>بازاربان یک سامانه رصد هوشمند بازار است که قیمت‌های بازار تهران، ارزهای دیجیتال و فارکس را در یک نمای واحد کنار هم می‌آورد.</p>
<p>هدف ما این است که کاربر با یک نگاه، وضعیت کلی بازار، تغییرهای مهم و تحلیل‌های هوشمند را ببیند و برای تصمیم‌گیری آماده‌تر باشد.</p>
<p>در نسخه‌های آینده، ربات ترید خودکار نیز به بازاربان اضافه می‌شود تا اجرای استراتژی‌ها با دقت و سرعت بیشتری انجام شود.</p>
</div>
</section>

<?php elseif ($tab === 'contact'): ?>
<section>
<h2>تماس با ما</h2>
<p class="lead">برای ارتباط سریع، روی هر روش کلیک کنید؛ اپلیکیشن مربوطه روی موبایل باز می‌شود.</p>
<div class="contact-grid">
<a class="contact-card" href="tel:+989137564607">
<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M6 3h4l2 5-3 2a14 14 0 0 0 5 5l2-3 5 2v4a2 2 0 0 1-2 2A17 17 0 0 1 4 5a2 2 0 0 1 2-2Z"/></svg>
<span>تلفن<small>09137564607</small></span>
</a>
<a class="contact-card" href="mailto:mail@bazarban.ir">
<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M3 6h18v12H3z"/><path d="m3 7 9 6 9-6"/></svg>
<span>ایمیل<small>mail@bazarban.ir</small></span>
</a>
<a class="contact-card" href="https://instagram.com/bazarbanai">
<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17.5" cy="6.5" r=".8" fill="currentColor"/></svg>
<span>اینستاگرام<small>@bazarbanai</small></span>
</a>
<a class="contact-card" href="https://t.me/bazarbanai">
<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="m21 4-3 16-6-5-4 3 1-5 9-7-11 5-3-1 17-6Z"/></svg>
<span>تلگرام<small>@bazarbanai</small></span>
</a>
</div>
</section>
<?php endif; ?>

<footer>
قیمت‌های بازار تهران به تومان و اونس و نفت به دلار نمایش داده می‌شوند.
<span class="dot">•</span>
آخرین دریافت: <?php echo e($payload['generated_at'] ?? '—'); ?>
</footer>
</main>
</body>
</html>
