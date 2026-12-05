# Краулінг, robots.txt, Sitemap.xml та небезпека noindex

## RFC 9309 та файл robots.txt
Файл `/robots.txt` у корені домену керує доступом пошукових і AI-краулерів. Він повинен містити директиву `Sitemap: https://example.com/sitemap.xml`.
Помилкове правило `Disallow: /` для `Googlebot` або `*` повністю блокує сканування ресурсу. Водночас `robots.txt` керує лише скануванням, але не гарантує виключення вже проіндексованих URL без `noindex`.

## Критична помилка `noindex`
Директива `<meta name="robots" content="noindex">` або HTTP-заголовок `X-Robots-Tag: noindex` наказують Google, Bing, DuckDuckGo та Yahoo **повністю видалити сторінку з пошукової видачі**. Якщо `noindex` виявлено на головній сторінці в production, це критичний інцидент (`critical`), що обнуляє органічний трафік.

## Карта сайту `sitemap.xml`
XML-карта сайту прискорює виявлення нових або глибоких сторінок краулерами та полегшує індексацію через Google Search Console і Bing Webmaster Tools.
