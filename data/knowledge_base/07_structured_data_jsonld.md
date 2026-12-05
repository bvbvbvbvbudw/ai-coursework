# Структуровані дані Schema.org JSON-LD

## Призначення JSON-LD
Формат `<script type="application/ld+json">` описує сутності сайту машинозчитуваною мовою Schema.org. Це дає змогу Google формувати розширені сніпети (Rich Results), а AI-системам — будувати графи знань без неоднозначностей.

## Базові типи для різних категорій сайтів
- `Organization` та `WebSite` (із `SearchAction`) — для корпоративних ресурсів і SaaS.
- `SoftwareApplication` / `WebApplication` — для ІТ-продуктів із зазначенням `applicationCategory` та `offers`.
- `Product` із `Offer` та `AggregateRating` — для інтернет-магазинів (E-commerce).
- `FAQPage`, `Article`, `NewsArticle`, `Course` — для медіа, EdTech і довідкових порталів.
- Наявність релевантного JSON-LD підсилює GEO-готовність та точність класифікації бізнесу.
