# shreyaskousik.com

Source for the personal website served at <https://shreyaskousik.com> from the GitHub repository `skousik/skousik.github.io`.
The site is a [Quarto](https://quarto.org) website (tested with Quarto 1.11.9) with three parts:

- `index.qmd` is the home page.
- `teaching/index.qmd` is the teaching page, served at `/teaching/`.
- `blog/` is the blog, served at `/blog/`, with one folder per post (for example `blog/oryx-and-crake/`).

The ME 3017 textbook is a separate repository, `skousik/me3017-textbook`, served at `/me3017-textbook/`.
Its link on the teaching page works only on the published site, not in a local preview.

The look comes from `style/blog-light.scss`, `style/blog-dark.scss`, and `style/blog.scss`.

## Adding a blog post

1. Make a folder in `blog/` whose name is the post's short title, for example `blog/future-of-robotics-research/`.
2. Put the post in `index.qmd` inside it, with `title`, `description`, `author`, `date`, and `categories` in the front matter (copy the front matter of any existing post).
3. Keep the post's figures, scripts, and `references.bib` in the same folder.

A folder under `blog/_drafts/` is not rendered.
The 43 posts moved from the old Blogspot blog can be regenerated with `python3 -I tools/convert_blogger.py feed.json blog/ image-cache/`, which replaces every post whose front matter has a `blogspot-url`.

## Previewing and publishing

Run `quarto preview` to preview the site, or `quarto render` to build it into `_site/`.
Every push to `main` runs `.github/workflows/publish.yml`, which renders the site and deploys `_site/` to GitHub Pages.
Before the first deploy, set **Settings > Pages > Build and deployment > Source** to **GitHub Actions**.
