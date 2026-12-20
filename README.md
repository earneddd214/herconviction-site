# Her Conviction

Public editorial site for Her Conviction, published at <https://herconviction.com/>.

Page text lives in [`content/`](content/). One stylesheet, [`assets/site.css`](assets/site.css), is shared by every page.

The site is published from `main` after GitHub Pages is set to GitHub Actions. `build.py` writes `dist/CNAME` with `herconviction.com` so Pages can bind the custom domain.

## Preview locally

```bash
python3 -m pip install -r requirements.txt
python3 build.py
python3 -m http.server -d dist
```

Open <http://localhost:8000/>.

`build.py` reads [`site.yml`](site.yml). That file currently sets:

```yaml
base_url: https://herconviction.com/
```

Canonical URLs, the 404 page, the sitemap, and the published editor config follow that value. Page links and assets use root-relative `/` paths so CSS, images, pillar pages, articles, and `/admin/` work at the custom domain.

## Editorial desk

Editors draft in Decap CMS at `/admin/` on the published site:

<https://herconviction.com/admin/>

The desk uses `publish_mode: editorial_workflow`:

1. **Draft** — the piece is saved and is not on `main`.
2. **In Review** — an editor reviews the draft.
3. **Ready** — the piece is approved and published to `main`.

A push to `main` runs [`.github/workflows/deploy.yml`](.github/workflows/deploy.yml), which builds the site and deploys it to GitHub Pages.

Collections:

- **Articles** — `content/articles/`. Each piece has a title, subtitle, date, pillar, content type (Reporting, Analysis, Opinion, or Sponsored), format (Article, Tips, or Story), summary, optional cover, sources, and body.
- **Quotes** — `content/quotes/`. Each quote has verified wording, attribution, a source, an optional pillar, and a homepage featured flag.
- **Pillars** — the seven pillar pages in `content/pillars/`.
- **Static Pages** — Home, About, Editorial Policy, and Privacy Policy.

The site is populated with original articles, practical tips, historical stories, and attributed quotes across all seven pillars.

GitHub login for `/admin/` needs an OAuth proxy, because GitHub Pages cannot hold the client secret. The worker source is in [`cms-auth/`](cms-auth/). After that worker is deployed, set `backend.base_url` in [`admin/config.yml`](admin/config.yml) to the worker origin and set `auth_endpoint` to `auth`. Do not put the client secret in this repository.

Until that login is connected, editors can still change the Markdown files in `content/` and commit them to `main`.

## Custom domain

1. [`site.yml`](site.yml) sets `base_url: https://herconviction.com/`.
2. `build.py` writes `dist/CNAME` whose only line is `herconviction.com`.
3. Point DNS at GitHub Pages, then set the custom domain in the repository Pages settings.
4. Rebuild. Canonical links, the 404 page, the sitemap, and the editor `site_url` follow `site.yml`.
5. [`robots.txt`](robots.txt) allows crawling and points to `https://herconviction.com/sitemap.xml`.

## Contact

Editorial contact: [contact@herconviction.com](mailto:contact@herconviction.com).
