/**
 * SetuAI v2 — schemes.js
 * Scheme listing page: pagination, keyword search, filters, semantic RAG search.
 */

const schemesPage = {
  currentPage:    1,
  perPage:        18,
  total:          0,
  currentCategory:'',
  currentState:   '',
  currentSearch:  '',
  searchDebounce: null,

  async init() {
    // Parse URL params first
    const params = new URLSearchParams(window.location.search);
    const q   = params.get('search')   || '';
    const cat = params.get('category') || '';
    if (q)   { this.currentSearch   = q;   document.getElementById('scheme-search').value = q; }
    if (cat) { this.currentCategory = cat; }

    await this.loadCategories();
    await this.loadSchemes();
    this.bindEvents();

    if (q && q.length > 14) this.triggerSemanticSearch(q);
  },

  bindEvents() {
    // Search
    const searchEl = document.getElementById('scheme-search');
    searchEl.addEventListener('input', e => {
      clearTimeout(this.searchDebounce);
      this.currentSearch = e.target.value.trim();
      this.currentPage   = 1;
      this.searchDebounce = setTimeout(() => {
        this.loadSchemes();
        if (this.currentSearch.length > 14) this.triggerSemanticSearch(this.currentSearch);
        else document.getElementById('semantic-results').classList.add('hidden');
      }, 380);
    });
    searchEl.addEventListener('keydown', e => {
      if (e.key === 'Enter') { clearTimeout(this.searchDebounce); this.loadSchemes(); }
    });

    // Category filter (event delegation)
    document.getElementById('category-filters').addEventListener('click', e => {
      const btn = e.target.closest('[data-category]');
      if (!btn) return;
      document.querySelectorAll('[data-category]').forEach(b => {
        b.classList.remove('active');
        b.setAttribute('aria-selected', 'false');
      });
      btn.classList.add('active');
      btn.setAttribute('aria-selected', 'true');
      this.currentCategory = btn.dataset.category;
      this.currentPage = 1;
      this.loadSchemes();
    });

    // State filters
    document.querySelectorAll('[data-state]').forEach(btn => {
      btn.addEventListener('click', () => {
        document.querySelectorAll('[data-state]').forEach(b => {
          b.classList.remove('active');
          b.setAttribute('aria-selected', 'false');
        });
        btn.classList.add('active');
        btn.setAttribute('aria-selected', 'true');
        this.currentState = btn.dataset.state;
        this.currentPage  = 1;
        this.loadSchemes();
      });
    });

    // Reset
    document.getElementById('reset-filters').addEventListener('click', () => {
      this.currentSearch   = '';
      this.currentCategory = '';
      this.currentState    = '';
      this.currentPage     = 1;
      document.getElementById('scheme-search').value = '';
      document.querySelectorAll('[data-category]').forEach((b, i) => {
        b.classList.toggle('active', i === 0);
        b.setAttribute('aria-selected', i === 0 ? 'true' : 'false');
      });
      document.querySelectorAll('[data-state]').forEach((b, i) => {
        b.classList.toggle('active', i === 0);
        b.setAttribute('aria-selected', i === 0 ? 'true' : 'false');
      });
      document.getElementById('semantic-results').classList.add('hidden');
      this.loadSchemes();
    });
  },

  async loadCategories() {
    try {
      const cats  = await app.api('/api/schemes/categories');
      const cont  = document.getElementById('category-filters');
      let   total = 0;

      cats.forEach(c => {
        total += c.count;
        const btn = document.createElement('button');
        btn.className  = 'filter-btn';
        btn.dataset.category = c.category || '';
        btn.setAttribute('role', 'option');
        const active = this.currentCategory === (c.category || '');
        if (active) { btn.classList.add('active'); btn.setAttribute('aria-selected', 'true'); }
        else        { btn.setAttribute('aria-selected', 'false'); }
        btn.innerHTML  = c.category || 'General';
        const span = document.createElement('span');
        span.className = 'filter-btn__count';
        span.textContent = c.count.toLocaleString('en-IN');
        btn.appendChild(span);
        cont.appendChild(btn);
      });

      const el = document.getElementById('cat-all-count');
      if (el) el.textContent = total.toLocaleString('en-IN');
      const hdr = document.getElementById('hdr-total');
      if (hdr) hdr.textContent = total.toLocaleString('en-IN');
    } catch (e) {
      console.warn('Could not load categories:', e);
    }
  },

  async loadSchemes() {
    const grid = document.getElementById('schemes-grid');
    // Show skeletons
    grid.innerHTML = '';
    for (let i = 0; i < 6; i++) {
      const sk = document.createElement('div');
      sk.className = 'skeleton';
      sk.style.height = '210px';
      sk.setAttribute('aria-hidden', 'true');
      grid.appendChild(sk);
    }
    document.getElementById('no-results').classList.add('hidden');

    try {
      const qs = new URLSearchParams({
        page:     this.currentPage,
        per_page: this.perPage,
        search:   this.currentSearch,
        category: this.currentCategory,
        state:    this.currentState,
      });

      const data = await app.api('/api/schemes?' + qs.toString());
      this.total = data.total;
      grid.innerHTML = '';

      if (!data.schemes.length) {
        document.getElementById('no-results').classList.remove('hidden');
        document.getElementById('pagination').innerHTML = '';
        document.getElementById('result-count').textContent = '';
        return;
      }

      document.getElementById('result-count').textContent =
        data.total.toLocaleString('en-IN') + ' schemes found';
      document.getElementById('schemes-meta').textContent =
        'Page ' + data.page + ' of ' + data.pages +
        ' · ' + data.total.toLocaleString('en-IN') + ' total schemes from myScheme.gov.in';

      const hdr = document.getElementById('schemes-header-title');
      if (hdr) hdr.textContent = this.currentCategory || 'All Government Schemes';

      data.schemes.forEach((scheme, i) => grid.appendChild(this.renderCard(scheme, i)));
      this.renderPagination(data.pages);
    } catch (e) {
      grid.innerHTML = `
        <div style="grid-column:1/-1;text-align:center;padding:60px;color:var(--text-muted);">
          <div style="font-size:2.5rem;margin-bottom:14px;">⚠️</div>
          <p style="font-weight:700;margin-bottom:8px;">Backend not reachable</p>
          <p style="font-size:0.85rem;">Make sure the server is running:<br>
          <code style="font-size:0.8rem;">uvicorn backend.main:app --reload</code></p>
        </div>`;
    }
  },

  renderCard(scheme, index) {
    const card = document.createElement('article');
    card.className = 'scheme-card';
    card.setAttribute('role', 'listitem');
    card.setAttribute('tabindex', '0');
    card.setAttribute('aria-label', scheme.name);

    const incTag = scheme.income_max
      ? `<span class="scheme-card__tag">💰 ≤ ₹${(scheme.income_max / 100000).toFixed(1)}L</span>`
      : '';
    const ageTag = (scheme.age_min && scheme.age_max)
      ? `<span class="scheme-card__tag">👤 ${scheme.age_min}–${scheme.age_max} yrs</span>`
      : scheme.age_min
        ? `<span class="scheme-card__tag">👤 ${scheme.age_min}+ yrs</span>`
        : '';
    const genderTag = scheme.gender_restriction
      ? `<span class="scheme-card__tag">👥 ${scheme.gender_restriction}</span>`
      : '';

    card.innerHTML = `
      <div class="scheme-card__header">
        <span class="scheme-card__dept">${scheme.department || 'Government of India'}</span>
        <span class="scheme-card__category-badge">${scheme.category || 'General'}</span>
      </div>
      <div class="scheme-card__title">${scheme.name}</div>
      <div class="scheme-card__desc">${scheme.description || 'No summary available.'}</div>
      <div class="scheme-card__tags">
        <span class="scheme-card__tag">🏛️ ${scheme.state || 'Central'}</span>
        ${incTag}${ageTag}${genderTag}
      </div>
      <div class="scheme-card__footer">
        <span class="scheme-card__verified">✅ myScheme Verified</span>
        <a href="scheme-detail.html?id=${scheme.scheme_id}" class="btn btn--blue btn--sm"
           aria-label="Check eligibility for ${scheme.name}">Check →</a>
      </div>`;

    card.addEventListener('click', e => {
      if (e.target.tagName !== 'A' && e.target.tagName !== 'BUTTON')
        window.location.href = 'scheme-detail.html?id=' + scheme.scheme_id;
    });
    card.addEventListener('keydown', e => {
      if (e.key === 'Enter') window.location.href = 'scheme-detail.html?id=' + scheme.scheme_id;
    });
    return card;
  },

  renderPagination(totalPages) {
    const cont = document.getElementById('pagination');
    if (!cont || totalPages <= 1) { if (cont) cont.innerHTML = ''; return; }
    cont.innerHTML = '';
    const p = this.currentPage;

    const prev = document.createElement('button');
    prev.className   = 'pagination__btn';
    prev.textContent = '← Prev';
    prev.disabled    = p === 1;
    prev.setAttribute('aria-label', 'Previous page');
    prev.onclick = () => { if (p > 1) { this.currentPage--; this.loadSchemes(); window.scrollTo(0, 0); } };
    cont.appendChild(prev);

    this._pageNums(p, totalPages).forEach(pg => {
      if (pg === '…') {
        const el = document.createElement('span');
        el.textContent = '…';
        el.setAttribute('aria-hidden', 'true');
        el.style.cssText = 'padding:0 6px;color:#94A3B8;align-self:center;';
        cont.appendChild(el);
        return;
      }
      const btn = document.createElement('button');
      btn.className   = 'pagination__btn' + (pg === p ? ' active' : '');
      btn.textContent = pg;
      btn.setAttribute('aria-label', 'Page ' + pg);
      if (pg === p) btn.setAttribute('aria-current', 'page');
      btn.onclick = () => { this.currentPage = pg; this.loadSchemes(); window.scrollTo(0, 0); };
      cont.appendChild(btn);
    });

    const next = document.createElement('button');
    next.className   = 'pagination__btn';
    next.textContent = 'Next →';
    next.disabled    = p === totalPages;
    next.setAttribute('aria-label', 'Next page');
    next.onclick = () => { if (p < totalPages) { this.currentPage++; this.loadSchemes(); window.scrollTo(0, 0); } };
    cont.appendChild(next);
  },

  _pageNums(cur, total) {
    const pages = [];
    if (total <= 7) { for (let i = 1; i <= total; i++) pages.push(i); return pages; }
    pages.push(1);
    if (cur > 3)  pages.push('…');
    const s = Math.max(2, cur - 1), e = Math.min(total - 1, cur + 1);
    for (let i = s; i <= e; i++) pages.push(i);
    if (cur < total - 2) pages.push('…');
    pages.push(total);
    return pages;
  },

  async triggerSemanticSearch(query) {
    try {
      const res = await app.api('/api/schemes/search/semantic?q=' + encodeURIComponent(query) + '&n=5');
      if (!res.results?.length) { document.getElementById('semantic-results').classList.add('hidden'); return; }

      const cont  = document.getElementById('semantic-results');
      const cards = document.getElementById('semantic-cards');
      cards.innerHTML = '';
      cont.classList.remove('hidden');

      res.results.forEach(r => {
        const card = document.createElement('article');
        card.className = 'scheme-card';
        card.setAttribute('role', 'listitem');
        card.innerHTML = `
          <div class="scheme-card__header">
            <span class="scheme-card__dept">ChromaDB Vector Match</span>
            <span class="badge badge--purple">Match: ${(r.relevance_score * 100).toFixed(0)}%</span>
          </div>
          <div class="scheme-card__title">${r.scheme_name}</div>
          <div class="scheme-card__desc">${r.snippet}</div>
          <div class="scheme-card__footer">
            <span></span>
            <a href="scheme-detail.html?id=${r.scheme_id}" class="btn btn--blue btn--sm">Details →</a>
          </div>`;
        cards.appendChild(card);
      });
    } catch (e) {
      console.warn('Semantic search error:', e);
    }
  },
};

document.addEventListener('DOMContentLoaded', () => schemesPage.init());
