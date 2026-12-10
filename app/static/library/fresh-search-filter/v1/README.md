# Fresh Search Filter v1.0.0

Approved reusable UI contract (initial Ema implementation; production acceptance pending).
One search/filter field, optional suggestion dropdown, full results in the normal list.
- From two characters: debounce 250 ms, cancel previous requests, ignore stale responses. No AI.
- Enter, Search or Show all submits the actual filter and returns full paginated results, not just suggestions. Preserve query/scope and show count, no results, partial coverage and errors. Clear restores original list.
- Scope and permissions are enforced server-side for suggestions and list, not by client filtering. Never leak inaccessible data. Use literal text, bound parameters, and same-origin links; CSRF for POST.
- Keep ordinary row actions, sorting, selected scope and responsive layout. Do not mix background unfiltered refresh into a filtered list. Reset selections on filter change. Keyboard: Enter submits; Esc closes suggestions; ArrowDown moves focus to first suggestion.
- Suggestions use only fast indexed fields, full search may additionally query slower sources (e.g. IMAP content); report incomplete coverage. No result count invented.
- Each adapter defines fields: Ema mail sender/recipient/subject/body, tasks title/description/status, CRM contacts name/email/company/phone, projects name/description, Eda invoices numbers/partner/amount/description, Linda posts text/channel/status, Viki product SKU/name/description/category. Domain-specific permissions and normalized search semantics remain in the adapter.

## Integration
Copy the versioned JS/CSS unchanged; styles can use app CSS variables. Include as deferred JS. Render a real GET form with server list filtering as progressive enhancement. Example:
```html
<form class="fresh-search" data-fresh-search data-suggest-url="/search/suggest" data-csrf="SERVER_CSRF" method="get" action="/items">
  <input type="hidden" name="scope" value="42" data-search-scope="number">
  <input type="search" name="q" value="" maxlength="160" autocomplete="off" aria-label="Hledat" aria-controls="search-results" aria-expanded="false">
  <button type="submit">Hledat</button>
  <div id="search-results" class="fresh-search-panel" data-search-panel hidden>
    <div class="fresh-search-status" data-search-status role="status" aria-live="polite"></div>
    <div class="fresh-search-items" data-search-items></div>
    <button type="submit">Zobrazit všechny výsledky</button>
  </div>
</form>
```
Suggestions POST JSON {q, scope?}; respond {results:[{title,subtitle?,meta?,url}],has_more?}. Only same-origin links. Full filter GET q/scope/page; server renders ordinary list, count and pagination. Add clear link preserving scope. Prefer accent-insensitive matching where supported; never claim if not implemented.
Acceptance: rapid typing, cancel stale, empty/failed suggestions, enter/show all, pagination, clear, mobile, keyboard, unauthorized item, special characters, row actions and partial results. Treat deployment and live verification as distinct from CI.
Source: Ema PR #122. Reuse this standard in subsequent implementations instead of writing new dropdowns.
