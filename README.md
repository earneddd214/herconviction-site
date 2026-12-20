# Her Conviction

Private Phase 3 preview of the Her Conviction editorial site. The public domain `herconviction.com` is not connected. Search engines are asked not to index this preview.

Page text lives in [`content/`](content/). One stylesheet, [`assets/site.css`](assets/site.css), is shared by every page.

The preview is published from `main` at <https://earneddd214.github.io/herconviction-site/> after GitHub Pages is set to GitHub Actions.

## Preview locally

```bash
python3 -m pip install -r requirements.txt
python3 build.py
python3 -m http.server -d dist
```

Open <http://localhost:8000/>.

`build.py` reads [`site.yml`](site.yml). That file currently sets:

```yaml
base_url: https://earneddd214.github.io/herconviction-site/
```

Canonical URLs, the 404 page, and the published editor config follow that value. Page links and assets are relative, so the same build also works under the project path `/herconviction-site/`.

## Editorial desk

Editors draft in Decap CMS at `/admin/` on the published preview:

<https://earneddd214.github.io/herconviction-site/admin/>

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

The preview is populated with original articles, practical tips, historical stories, and attributed quotes across all seven pillars. Sample layout pieces are no longer published.

GitHub login for `/admin/` needs an OAuth proxy, because GitHub Pages cannot hold the client secret. The worker source is in [`cms-auth/`](cms-auth/). After that worker is deployed, set `backend.base_url` in [`admin/config.yml`](admin/config.yml) to the worker origin and set `auth_endpoint` to `auth`. Do not put the client secret in this repository.

Until that login is connected, editors can still change the Markdown files in `content/` and commit them to `main`.

## Connect herconviction.com after approval

Do not add a `CNAME` file until launch is approved.

1. Change the one line in [`site.yml`](site.yml) to `base_url: https://herconviction.com/`.
2. Add a repo-root `CNAME` file whose only line is `herconviction.com`.
3. Point DNS at GitHub Pages, then set the custom domain in the repository Pages settings.
4. Rebuild. Canonical links, the 404 page, and the editor `site_url` will follow `site.yml`.
5. Remove the preview `noindex` tags and the `Disallow: /` rule in `robots.txt` only when the site is approved for public launch.

## Contact

Editorial contact: [contact@herconviction.com](mailto:contact@herconviction.com).
