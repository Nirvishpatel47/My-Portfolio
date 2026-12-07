"""
Nirvish Patel Portfolio — FastAPI Server & Live Full-Control HTML Dashboard
=========================================================================
Single-file FastAPI application that:
1. Serves all static portfolio HTML pages with clean extensionless URLs.
2. Provides a mobile-friendly Control Dashboard at `/dashboard` where you can
   edit EVERYTHING: Hero, CTAs, Social links, Projects (including Live/GitHub/Video
   links, mockup lines, case studies), Experience, About, Contact, Global Brand/Footer,
   Custom Sections, Page SEO, and Raw HTML.
3. Mutates the actual `.html` files (and `sitemap.xml`) directly on disk so
   changes appear immediately on the live server AND remain 100% static-host ready.

Run locally:
    uvicorn main:app --reload --port 8000
Or:
    python main.py
"""

from __future__ import annotations

import datetime
import html as html_lib
import mimetypes
import re
import shutil
from pathlib import Path
from typing import List, Optional

import uvicorn
from bs4 import BeautifulSoup
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
SITE_ORIGIN = "https://nirvish.madefornothing.com"

app = FastAPI(
    title="Nirvish Patel Portfolio Server",
    description="Live FastAPI server & full-control HTML-mutating portfolio dashboard.",
    version="1.1.0",
)


# =============================================================================
# Pydantic Schemas
# =============================================================================
class StatusItemIn(BaseModel):
    label: str
    value: str


class HeroUpdateIn(BaseModel):
    eyebrow: str
    heading: str
    intro: str
    cta1_label: str = "Explore my work →"
    cta1_href: str = "/work/"
    cta2_label: str = "Get in touch"
    cta2_href: str = "/contact/"
    github_url: str = "https://github.com/nirvishpatel47"
    linkedin_url: str = "https://www.linkedin.com/in/nirvishpatel47/"
    madefornothing_url: str = "https://madefornothing.com/"
    projects_label: str = "Portfolio Showcase"
    projects_title: str = "Selected Projects"
    projects_desc: str = ""
    callout_label: str = "Collaboration"
    callout_heading: str = "Have a project in mind?"
    callout_lead: str = ""
    callout_btn_label: str = "Start a conversation →"
    callout_btn_href: str = "/contact/"
    status_items: List[StatusItemIn] = Field(default_factory=list)


class MockupLineIn(BaseModel):
    tag: str
    text: str


class ProjectIn(BaseModel):
    title: str
    slug: Optional[str] = None
    category: str = "selected"  # "selected" | "other"
    badge_primary: str = "Independent System"
    badge_primary_style: str = "independent"  # "client" | "independent" | "intern"
    badge_secondary: str = "2026"
    description: str
    bullets: List[str] = Field(default_factory=list)
    tech_stack: List[str] = Field(default_factory=list)
    mockup_title: Optional[str] = None
    mockup_lines: List[MockupLineIn] = Field(default_factory=list)
    live_url: Optional[str] = None
    github_url: Optional[str] = None
    video_url: Optional[str] = None
    feature_on_home: bool = True
    create_case_study: bool = True
    case_study_overview: Optional[str] = None
    case_study_architecture: Optional[str] = None


class ExperienceIn(BaseModel):
    organization: str
    role: str
    badge: str = "Independent"
    badge_style: str = "independent"  # "independent" | "intern" | "client"
    dates: str
    meta_pills: List[str] = Field(default_factory=list)
    external_label: Optional[str] = None
    external_url: Optional[str] = None
    summary: str
    bullets: List[str] = Field(default_factory=list)
    position: str = "top"  # "top" | "bottom"


class AboutFactIn(BaseModel):
    label: str
    value: str
    href: Optional[str] = None


class AboutUpdateIn(BaseModel):
    heading: str
    paragraphs: List[str] = Field(default_factory=list)
    tech_stack: List[str] = Field(default_factory=list)
    facts: List[AboutFactIn] = Field(default_factory=list)


class ContactUpdateIn(BaseModel):
    email: str
    primary_note: str
    linkedin_url: str
    linkedin_handle: str
    github_url: str
    github_handle: str
    madefornothing_url: str
    madefornothing_handle: str
    location_text: str
    availability_text: str


class GlobalSiteIn(BaseModel):
    brand_name: str
    footer_text: str


class PageSeoIn(BaseModel):
    page_path: str
    title: str
    description: str


class RawHtmlIn(BaseModel):
    page_path: str
    html_content: str


class CustomBlockIn(BaseModel):
    page_path: str = "index.html"
    block_id: Optional[str] = None
    label: str = "Note"
    heading: str
    body_html: str


# =============================================================================
# HTML File Helpers
# =============================================================================
def safe_html_path(rel_path: str) -> Path:
    clean = rel_path.strip().lstrip("/").replace("\\", "/")
    target = (BASE_DIR / clean).resolve()
    if not str(target).startswith(str(BASE_DIR)) or target.suffix.lower() != ".html":
        raise HTTPException(status_code=400, detail="Invalid HTML file path.")
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"File not found: {clean}")
    return target


def read_soup(path: Path) -> BeautifulSoup:
    return BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")


def write_soup(path: Path, soup: BeautifulSoup) -> None:
    path.write_text(str(soup), encoding="utf-8")


def slugify(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9\s-]", "", text).strip().lower()
    s = re.sub(r"[\s_-]+", "-", s)
    return s or "project"


def extract_slug_from_card(card: BeautifulSoup) -> str:
    if card.get("data-slug"):
        return card["data-slug"].strip()
    title_link = card.select_one(".showcase-title a")
    if title_link and title_link.get("href"):
        href = title_link["href"].strip("/")
        parts = href.split("/")
        if len(parts) >= 2 and parts[0] == "work":
            return parts[1]
    title_el = card.select_one(".showcase-title")
    return slugify(title_el.get_text(strip=True)) if title_el else "project"


def parse_showcase_card(card: BeautifulSoup, category: str) -> dict:
    badges = card.select(".showcase-meta-top .badge")
    badge_primary = badges[0].get_text(strip=True) if len(badges) > 0 else ""
    badge_secondary = badges[1].get_text(strip=True) if len(badges) > 1 else ""
    badge_style = "independent"
    if len(badges) > 0:
        cls = badges[0].get("class", [])
        if "badge-client" in cls:
            badge_style = "client"
        elif "badge-intern" in cls:
            badge_style = "intern"

    title_el = card.select_one(".showcase-title")
    title_link = card.select_one(".showcase-title a")
    title = title_el.get_text(strip=True) if title_el else ""
    slug = extract_slug_from_card(card)
    case_href = title_link.get("href") if title_link else None

    desc_el = card.select_one(".showcase-text")
    description = " ".join(desc_el.get_text(" ", strip=True).split()) if desc_el else ""

    bullets = [
        " ".join(li.get_text(" ", strip=True).split())
        for li in card.select(".showcase-bullets li")
    ]
    tech_stack = [p.get_text(strip=True) for p in card.select(".tech-pills-row .tech-pill")]

    mockup_title_el = card.select_one(".mockup-title")
    mockup_title = mockup_title_el.get_text(strip=True) if mockup_title_el else ""
    mockup_lines = []
    for item in card.select(".mockup-preview-item"):
        lead = item.select_one(".mockup-tag-lead")
        tag = lead.get_text(strip=True).rstrip(":") if lead else ""
        full_text = " ".join(item.get_text(" ", strip=True).split())
        if lead:
            lead_txt = lead.get_text(strip=True)
            if full_text.startswith(lead_txt):
                full_text = full_text[len(lead_txt):].strip()
        mockup_lines.append({"tag": tag, "text": full_text})

    live_url = None
    github_url = None
    video_url = None
    for a in card.select(".showcase-footer a"):
        href = (a.get("href") or "").strip()
        txt = a.get_text(" ", strip=True).lower()
        if "github.com" in href:
            github_url = href
        elif "youtube.com" in href or "youtu.be" in href or "video" in txt:
            video_url = href
        elif href.startswith("http"):
            live_url = href

    return {
        "title": title,
        "slug": slug,
        "category": category,
        "badge_primary": badge_primary,
        "badge_primary_style": badge_style,
        "badge_secondary": badge_secondary,
        "description": description,
        "bullets": bullets,
        "tech_stack": tech_stack,
        "mockup_title": mockup_title,
        "mockup_lines": mockup_lines,
        "live_url": live_url,
        "github_url": github_url,
        "video_url": video_url,
        "has_case_study": bool(case_href) or (BASE_DIR / "work" / slug / "index.html").exists(),
    }


def build_showcase_card_html(p: ProjectIn, slug: str, reverse: bool = False, include_bullets: bool = False) -> str:
    card_cls = "showcase-card reverse" if reverse else "showcase-card"
    badge_cls = {
        "client": "badge-client",
        "intern": "badge-intern",
    }.get(p.badge_primary_style, "badge-independent")

    mockup_title = html_lib.escape(p.mockup_title or p.title)
    mockup_items_html = ""
    lines = p.mockup_lines or [
        MockupLineIn(tag="PROJECT", text=p.title),
        MockupLineIn(tag="TYPE", text=p.badge_primary),
        MockupLineIn(tag="STACK", text=" • ".join(p.tech_stack[:4]) or "Web System"),
    ]
    for line in lines:
        if line.tag or line.text:
            mockup_items_html += (
                f'                  <div class="mockup-preview-item">\n'
                f'                    <span class="mockup-tag-lead">{html_lib.escape(line.tag.rstrip(":"))}:</span> '
                f'{html_lib.escape(line.text)}\n'
                f'                  </div>\n'
            )

    case_url = f"/work/{slug}/"
    has_case_study = p.create_case_study or (BASE_DIR / "work" / slug / "index.html").exists()
    title_inner = (
        f'<a href="{case_url}">{html_lib.escape(p.title)}</a>'
        if has_case_study
        else html_lib.escape(p.title)
    )

    bullets_html = ""
    if include_bullets and p.bullets:
        lis = "\n".join(f"                  <li>{html_lib.escape(b)}</li>" for b in p.bullets if b.strip())
        if lis:
            bullets_html = f'                <ul class="showcase-bullets">\n{lis}\n                </ul>\n'

    pills_html = "\n".join(
        f'                  <span class="tech-pill">{html_lib.escape(t.strip())}</span>'
        for t in p.tech_stack
        if t.strip()
    )

    left_links = []
    if has_case_study:
        left_links.append(f'<a href="{case_url}" class="showcase-link-btn">Case Study &rarr;</a>')
    if p.live_url:
        left_links.append(
            f'<a href="{html_lib.escape(p.live_url)}" target="_blank" rel="noopener noreferrer" class="showcase-link-btn">Live Site &nearr;</a>'
        )
    if p.video_url:
        left_links.append(
            f'<a href="{html_lib.escape(p.video_url)}" target="_blank" rel="noopener noreferrer" class="showcase-link-btn">Watch Demo &nearr;</a>'
        )

    right_link = ""
    if p.github_url:
        right_link = (
            f'                <a href="{html_lib.escape(p.github_url)}" target="_blank" '
            f'rel="noopener noreferrer" class="showcase-link-btn">GitHub &rarr;</a>\n'
        )

    secondary_badge_html = (
        f'<span class="badge badge-independent">{html_lib.escape(p.badge_secondary)}</span>'
        if p.badge_secondary
        else ""
    )

    return f"""          <article class="{card_cls}" data-slug="{html_lib.escape(slug)}">
            <div class="showcase-visual">
              <div class="mockup-window">
                <div class="mockup-header">
                  <span class="mockup-dot"></span><span class="mockup-dot"></span><span class="mockup-dot"></span>
                  <span class="mockup-title">{mockup_title}</span>
                </div>
                <div class="mockup-body">
{mockup_items_html}                </div>
              </div>
            </div>

            <div class="showcase-body">
              <div class="showcase-header">
                <div class="showcase-meta-top">
                  <span class="badge {badge_cls}">{html_lib.escape(p.badge_primary)}</span>
                  {secondary_badge_html}
                </div>
                <h3 class="showcase-title">
                  {title_inner}
                </h3>
                <p class="showcase-text">
                  {html_lib.escape(p.description)}
                </p>
{bullets_html}                <div class="tech-pills-row">
{pills_html}
                </div>
              </div>

              <div class="showcase-footer">
                <div class="showcase-links">
                  {' '.join(left_links)}
                </div>
{right_link}              </div>
            </div>
          </article>"""


def generate_case_study_html(p: ProjectIn, slug: str) -> str:
    title_esc = html_lib.escape(p.title)
    desc_esc = html_lib.escape(p.description)
    badge_esc = html_lib.escape(p.badge_primary)
    stack_str = " • ".join(p.tech_stack[:3]) if p.tech_stack else "Web Engineering"
    overview = html_lib.escape(p.case_study_overview or p.description)
    arch = html_lib.escape(
        p.case_study_architecture
        or "Built with a focus on clean architecture, maintainable code, and responsive usability."
    )

    bullets_html = ""
    if p.bullets:
        bullets_html = "<ul>\n" + "\n".join(
            f"            <li>{html_lib.escape(b)}</li>" for b in p.bullets if b.strip()
        ) + "\n          </ul>"

    action_buttons = []
    if p.live_url:
        action_buttons.append(
            f'<a href="{html_lib.escape(p.live_url)}" target="_blank" rel="noopener noreferrer" class="btn btn-primary">Live Deployment &rarr;</a>'
        )
    if p.github_url:
        action_buttons.append(
            f'<a href="{html_lib.escape(p.github_url)}" target="_blank" rel="noopener noreferrer" class="btn btn-secondary">GitHub Repository &rarr;</a>'
        )

    tech_rows = "\n".join(
        f"                <tr><td class=\"spec-table-key\">Technology</td><td>{html_lib.escape(t)}</td><td>Core system component</td></tr>"
        for t in p.tech_stack
    ) or '                <tr><td class="spec-table-key">Stack</td><td>HTML / CSS / Python</td><td>Core system component</td></tr>'

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{title_esc} — Case Study • Nirvish Patel</title>
  <meta name="description" content="{desc_esc}">
  <link rel="canonical" href="{SITE_ORIGIN}/work/{slug}/">
  <link rel="icon" type="image/x-icon" href="/favicon.ico">
  <link rel="icon" type="image/svg+xml" href="/favicon.svg">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Instrument+Serif:ital@0;1&family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@400;500&family=Newsreader:ital,opsz,wght@0,6..72,400..600;1,6..72,400&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="/styles.css">
  <script>
    (function() {{
      try {{
        var saved = localStorage.getItem('nirvish_theme_preference');
        var theme = saved || (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
        if (theme === 'dark') document.documentElement.setAttribute('data-theme', 'dark');
      }} catch (e) {{}}
    }})();
  </script>
</head>
<body>
  <header class="site-header">
    <div class="container header-inner">
      <a href="/" class="brand-title"><span class="brand-dot"></span><span>Nirvish Patel</span></a>
      <nav class="desktop-nav" aria-label="Main Navigation">
        <a href="/" class="nav-link">Home</a>
        <a href="/work/" class="nav-link active">Work</a>
        <a href="/experience/" class="nav-link">Experience</a>
        <a href="/about/" class="nav-link">About</a>
        <a href="/contact/" class="nav-link">Contact</a>
      </nav>
      <div class="header-actions">
        <button class="theme-toggle-btn" type="button" aria-label="Toggle theme">
          <span class="theme-icon"></span><span class="theme-text">Dark</span>
        </button>
        <button id="mobile-menu-btn" class="mobile-menu-btn" type="button" aria-label="Open menu" aria-expanded="false">☰ Menu</button>
      </div>
    </div>
  </header>

  <div id="mobile-nav-drawer" class="mobile-nav-drawer" aria-label="Mobile Navigation">
    <a href="/" class="mobile-nav-link">Home</a>
    <a href="/work/" class="mobile-nav-link active">Work</a>
    <a href="/experience/" class="mobile-nav-link">Experience</a>
    <a href="/about/" class="mobile-nav-link">About</a>
    <a href="/contact/" class="mobile-nav-link">Contact</a>
  </div>

  <main>
    <article class="case-study-hero">
      <div class="container">
        <a href="/work/" class="case-breadcrumb">&larr; Back to all work</a>
        <div style="margin-bottom: 0.75rem;">
          <span class="badge badge-independent">{badge_esc}</span>
        </div>
        <h1 class="case-hero-heading">{title_esc}</h1>
        <p class="case-hero-lead">{desc_esc}</p>

        <div class="case-meta-grid">
          <div class="case-meta-item">
            <span class="case-meta-label">Category</span>
            <span class="case-meta-val">{badge_esc}</span>
          </div>
          <div class="case-meta-item">
            <span class="case-meta-label">Core Stack</span>
            <span class="case-meta-val">{html_lib.escape(stack_str)}</span>
          </div>
          <div class="case-meta-item">
            <span class="case-meta-label">Timeline</span>
            <span class="case-meta-val">{html_lib.escape(p.badge_secondary or '2026')}</span>
          </div>
          <div class="case-meta-item">
            <span class="case-meta-label">Author</span>
            <span class="case-meta-val">Nirvish Patel</span>
          </div>
        </div>

        <div class="case-actions-bar">
          {' '.join(action_buttons)}
        </div>
      </div>
    </article>

    <div class="container">
      <div class="case-prose-section">
        <section class="case-prose-block">
          <h2 class="case-prose-title">1. Overview &amp; Purpose</h2>
          <p>{overview}</p>
          {bullets_html}
        </section>

        <section class="case-prose-block">
          <h2 class="case-prose-title">2. Architecture &amp; Implementation</h2>
          <p>{arch}</p>
        </section>

        <section class="case-prose-block">
          <h2 class="case-prose-title">3. Verified Technologies</h2>
          <div class="spec-table-wrapper">
            <table class="spec-table">
              <thead>
                <tr><th>Layer</th><th>Technology</th><th>Role</th></tr>
              </thead>
              <tbody>
{tech_rows}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      <div class="case-next-footer">
        <div>
          <span class="section-label">Explore More</span>
          <h3 style="margin: 0;">Back to Selected Work</h3>
        </div>
        <a href="/work/" class="btn btn-secondary">All Projects &rarr;</a>
      </div>
    </div>
  </main>

  <footer class="site-footer">
    <div class="container footer-inner">
      <div class="footer-left">&copy; 2026 Nirvish Patel. Built with clarity and precision.</div>
      <nav class="footer-nav" aria-label="Footer Navigation">
        <a href="/">Home</a>
        <a href="/work/">Work</a>
        <a href="/experience/">Experience</a>
        <a href="/about/">About</a>
        <a href="/contact/">Contact</a>
      </nav>
    </div>
  </footer>
  <script src="/script.js"></script>
</body>
</html>
"""


def sync_case_study_page(slug: str, p: ProjectIn) -> None:
    case_file = BASE_DIR / "work" / slug / "index.html"
    if not case_file.exists():
        if p.create_case_study:
            case_file.parent.mkdir(parents=True, exist_ok=True)
            case_file.write_text(generate_case_study_html(p, slug), encoding="utf-8")
            update_sitemap_for_slug(slug, add=True)
        return

    soup = read_soup(case_file)
    h1 = soup.select_one(".case-hero-heading")
    if h1:
        h1.string = p.title.strip()
    lead = soup.select_one(".case-hero-lead")
    if lead:
        lead.string = p.description.strip()
    badge = soup.select_one(".case-study-hero .badge")
    if badge:
        badge.string = p.badge_primary.strip()
    if soup.title:
        soup.title.string = f"{p.title.strip()} — Case Study • Nirvish Patel"

    actions_bar = soup.select_one(".case-actions-bar")
    if actions_bar:
        for a in actions_bar.select("a"):
            href = a.get("href", "")
            txt = a.get_text(" ", strip=True).lower()
            if "github.com" in href:
                if p.github_url:
                    a["href"] = p.github_url.strip()
            elif p.live_url and ("live" in txt or "deployment" in txt or "visit" in txt or href.startswith("http")):
                a["href"] = p.live_url.strip()

        existing_hrefs = {a.get("href", "") for a in actions_bar.select("a")}
        if p.live_url and p.live_url.strip() not in existing_hrefs:
            new_a = soup.new_tag(
                "a",
                href=p.live_url.strip(),
                target="_blank",
                rel="noopener noreferrer",
                attrs={"class": "btn btn-primary"},
            )
            new_a.string = "Live Site →"
            actions_bar.insert(0, new_a)
        if p.github_url and p.github_url.strip() not in existing_hrefs:
            new_a = soup.new_tag(
                "a",
                href=p.github_url.strip(),
                target="_blank",
                rel="noopener noreferrer",
                attrs={"class": "btn btn-secondary"},
            )
            new_a.string = "GitHub Repository →"
            actions_bar.append(new_a)

    write_soup(case_file, soup)


def update_sitemap_for_slug(slug: str, add: bool = True) -> None:
    sitemap_path = BASE_DIR / "sitemap.xml"
    if not sitemap_path.exists():
        return
    text = sitemap_path.read_text(encoding="utf-8")
    target_loc = f"{SITE_ORIGIN}/work/{slug}/"
    today = datetime.date.today().isoformat()

    if add:
        if target_loc in text:
            return
        entry = (
            f"  <url>\n"
            f"    <loc>{target_loc}</loc>\n"
            f"    <lastmod>{today}</lastmod>\n"
            f"    <changefreq>monthly</changefreq>\n"
            f"    <priority>0.85</priority>\n"
            f"  </url>\n"
        )
        text = text.replace("</urlset>", entry + "</urlset>")
        sitemap_path.write_text(text, encoding="utf-8")
    else:
        pattern = re.compile(
            rf"\s*<url>\s*<loc>{re.escape(target_loc)}</loc>.*?</url>",
            re.DOTALL,
        )
        text = re.sub(pattern, "", text)
        sitemap_path.write_text(text, encoding="utf-8")


# =============================================================================
# API Endpoints: Hero, CTAs, Socials & Home Sections
# =============================================================================
@app.get("/api/hero")
def get_hero():
    soup = read_soup(BASE_DIR / "index.html")
    eyebrow = soup.select_one(".hero-eyebrow")
    heading = soup.select_one(".hero-heading")
    intro = soup.select_one(".hero-intro")

    cta_btns = soup.select(".hero-section .hero-cta-group a")
    cta1_label = cta_btns[0].get_text(strip=True) if len(cta_btns) > 0 else "Explore my work →"
    cta1_href = cta_btns[0].get("href", "/work/") if len(cta_btns) > 0 else "/work/"
    cta2_label = cta_btns[1].get_text(strip=True) if len(cta_btns) > 1 else "Get in touch"
    cta2_href = cta_btns[1].get("href", "/contact/") if len(cta_btns) > 1 else "/contact/"

    socials = soup.select(".hero-social-links a")
    gh_url = socials[0].get("href", "") if len(socials) > 0 else ""
    li_url = socials[1].get("href", "") if len(socials) > 1 else ""
    mfn_url = socials[2].get("href", "") if len(socials) > 2 else ""

    proj_sec = soup.select_one(".section-intro-bar")
    proj_lbl = proj_sec.select_one(".section-label").get_text(strip=True) if proj_sec and proj_sec.select_one(".section-label") else ""
    proj_title = proj_sec.select_one(".section-title").get_text(strip=True) if proj_sec and proj_sec.select_one(".section-title") else ""
    proj_desc = " ".join(proj_sec.select_one(".section-desc").get_text(" ", strip=True).split()) if proj_sec and proj_sec.select_one(".section-desc") else ""

    callout = soup.select_one(".contact-card-editorial")
    c_lbl = callout.select_one(".section-label").get_text(strip=True) if callout and callout.select_one(".section-label") else ""
    c_head = callout.select_one(".contact-heading").get_text(strip=True) if callout and callout.select_one(".contact-heading") else ""
    c_lead = " ".join(callout.select_one(".contact-lead").get_text(" ", strip=True).split()) if callout and callout.select_one(".contact-lead") else ""
    c_btn = callout.select_one(".hero-cta-group a") if callout else None
    c_btn_lbl = c_btn.get_text(strip=True) if c_btn else ""
    c_btn_href = c_btn.get("href", "/contact/") if c_btn else "/contact/"

    status_items = []
    for item in soup.select(".hero-status-row .status-item"):
        lbl = item.select_one(".status-item-label")
        val = item.select_one(".status-item-val")
        status_items.append({
            "label": lbl.get_text(strip=True) if lbl else "",
            "value": val.get_text(strip=True) if val else "",
        })
    return {
        "eyebrow": eyebrow.get_text(strip=True) if eyebrow else "",
        "heading": heading.get_text(strip=True) if heading else "",
        "intro": " ".join(intro.get_text(" ", strip=True).split()) if intro else "",
        "cta1_label": cta1_label,
        "cta1_href": cta1_href,
        "cta2_label": cta2_label,
        "cta2_href": cta2_href,
        "github_url": gh_url,
        "linkedin_url": li_url,
        "madefornothing_url": mfn_url,
        "projects_label": proj_lbl,
        "projects_title": proj_title,
        "projects_desc": proj_desc,
        "callout_label": c_lbl,
        "callout_heading": c_head,
        "callout_lead": c_lead,
        "callout_btn_label": c_btn_lbl,
        "callout_btn_href": c_btn_href,
        "status_items": status_items,
    }


@app.put("/api/hero")
def update_hero(payload: HeroUpdateIn):
    index_path = BASE_DIR / "index.html"
    soup = read_soup(index_path)

    eyebrow = soup.select_one(".hero-eyebrow")
    heading = soup.select_one(".hero-heading")
    intro = soup.select_one(".hero-intro")
    if eyebrow:
        eyebrow.string = payload.eyebrow.strip()
    if heading:
        heading.string = payload.heading.strip()
    if intro:
        intro.string = payload.intro.strip()

    cta_btns = soup.select(".hero-section .hero-cta-group a")
    if len(cta_btns) > 0:
        cta_btns[0].string = payload.cta1_label.strip()
        cta_btns[0]["href"] = payload.cta1_href.strip()
    if len(cta_btns) > 1:
        cta_btns[1].string = payload.cta2_label.strip()
        cta_btns[1]["href"] = payload.cta2_href.strip()

    socials = soup.select(".hero-social-links a")
    if len(socials) > 0:
        socials[0]["href"] = payload.github_url.strip()
    if len(socials) > 1:
        socials[1]["href"] = payload.linkedin_url.strip()
    if len(socials) > 2:
        socials[2]["href"] = payload.madefornothing_url.strip()

    proj_sec = soup.select_one(".section-intro-bar")
    if proj_sec:
        if proj_sec.select_one(".section-label"):
            proj_sec.select_one(".section-label").string = payload.projects_label.strip()
        if proj_sec.select_one(".section-title"):
            proj_sec.select_one(".section-title").string = payload.projects_title.strip()
        if proj_sec.select_one(".section-desc"):
            proj_sec.select_one(".section-desc").string = payload.projects_desc.strip()

    callout = soup.select_one(".contact-card-editorial")
    if callout:
        if callout.select_one(".section-label"):
            callout.select_one(".section-label").string = payload.callout_label.strip()
        if callout.select_one(".contact-heading"):
            callout.select_one(".contact-heading").string = payload.callout_heading.strip()
        if callout.select_one(".contact-lead"):
            callout.select_one(".contact-lead").string = payload.callout_lead.strip()
        c_btn = callout.select_one(".hero-cta-group a")
        if c_btn:
            c_btn.string = payload.callout_btn_label.strip()
            c_btn["href"] = payload.callout_btn_href.strip()

    status_row = soup.select_one(".hero-status-row")
    if status_row and payload.status_items:
        status_row.clear()
        for item in payload.status_items:
            div = soup.new_tag("div", attrs={"class": "status-item"})
            lbl = soup.new_tag("div", attrs={"class": "status-item-label"})
            lbl.string = item.label.strip()
            val = soup.new_tag("div", attrs={"class": "status-item-val"})
            val.string = item.value.strip()
            div.append(lbl)
            div.append(val)
            status_row.append(div)

    write_soup(index_path, soup)
    return {"status": "ok", "message": "Homepage hero, links & sections updated in index.html."}


# =============================================================================
# API Endpoints: Projects (Create, Read, Full Edit, Delete)
# =============================================================================
@app.get("/api/projects")
def list_projects():
    work_soup = read_soup(BASE_DIR / "work" / "index.html")
    home_soup = read_soup(BASE_DIR / "index.html")
    home_cards = {extract_slug_from_card(c): parse_showcase_card(c, "selected") for c in home_soup.select(".showcase-grid .showcase-card")}

    grids = work_soup.select(".showcase-grid")
    projects = []
    if len(grids) >= 1:
        for card in grids[0].select(".showcase-card"):
            item = parse_showcase_card(card, "selected")
            item["feature_on_home"] = item["slug"] in home_cards
            if item["slug"] in home_cards and not item["bullets"]:
                item["bullets"] = home_cards[item["slug"]]["bullets"]
            projects.append(item)
    if len(grids) >= 2:
        for card in grids[1].select(".showcase-card"):
            item = parse_showcase_card(card, "other")
            item["feature_on_home"] = item["slug"] in home_cards
            if item["slug"] in home_cards and not item["bullets"]:
                item["bullets"] = home_cards[item["slug"]]["bullets"]
            projects.append(item)
    return {"projects": projects}


@app.post("/api/projects")
def create_project(payload: ProjectIn):
    slug = slugify(payload.slug or payload.title)
    work_path = BASE_DIR / "work" / "index.html"
    home_path = BASE_DIR / "index.html"

    work_soup = read_soup(work_path)
    grids = work_soup.select(".showcase-grid")
    if not grids:
        raise HTTPException(status_code=500, detail="Could not locate .showcase-grid in work/index.html")

    target_grid = grids[0] if payload.category == "selected" or len(grids) < 2 else grids[1]
    existing_count = len(target_grid.select(".showcase-card"))
    card_html = build_showcase_card_html(payload, slug, reverse=(existing_count % 2 == 1), include_bullets=False)
    target_grid.append(BeautifulSoup(card_html, "html.parser"))
    write_soup(work_path, work_soup)

    if payload.feature_on_home:
        home_soup = read_soup(home_path)
        home_grid = home_soup.select_one(".showcase-grid")
        if home_grid:
            home_count = len(home_grid.select(".showcase-card"))
            home_card_html = build_showcase_card_html(payload, slug, reverse=(home_count % 2 == 1), include_bullets=True)
            home_grid.append(BeautifulSoup(home_card_html, "html.parser"))
            write_soup(home_path, home_soup)

    if payload.create_case_study:
        case_dir = BASE_DIR / "work" / slug
        case_dir.mkdir(parents=True, exist_ok=True)
        (case_dir / "index.html").write_text(generate_case_study_html(payload, slug), encoding="utf-8")
        update_sitemap_for_slug(slug, add=True)

    return {"status": "ok", "slug": slug, "message": f"Project '{payload.title}' added to HTML files."}


@app.put("/api/projects/{slug}")
def update_project(slug: str, payload: ProjectIn):
    work_path = BASE_DIR / "work" / "index.html"
    home_path = BASE_DIR / "index.html"
    target_slug = slugify(payload.slug or slug)

    # 1. Update in work/index.html
    work_soup = read_soup(work_path)
    grids = work_soup.select(".showcase-grid")
    found_in_work = False
    for grid_idx, grid in enumerate(grids):
        for card in grid.select(".showcase-card"):
            if extract_slug_from_card(card) == slug:
                is_rev = "reverse" in card.get("class", [])
                new_frag = BeautifulSoup(
                    build_showcase_card_html(payload, target_slug, reverse=is_rev, include_bullets=False),
                    "html.parser",
                )
                desired_grid_idx = 0 if payload.category == "selected" or len(grids) < 2 else 1
                if grid_idx == desired_grid_idx:
                    card.replace_with(new_frag)
                else:
                    card.decompose()
                    grids[desired_grid_idx].append(new_frag)
                found_in_work = True
                break
        if found_in_work:
            break

    if not found_in_work:
        raise HTTPException(status_code=404, detail=f"Project '{slug}' not found in work/index.html.")
    write_soup(work_path, work_soup)

    # 2. Sync in index.html
    home_soup = read_soup(home_path)
    home_grid = home_soup.select_one(".showcase-grid")
    if home_grid:
        home_card = None
        for c in home_grid.select(".showcase-card"):
            if extract_slug_from_card(c) == slug:
                home_card = c
                break

        if payload.feature_on_home:
            if home_card:
                is_rev = "reverse" in home_card.get("class", [])
                home_card.replace_with(
                    BeautifulSoup(
                        build_showcase_card_html(payload, target_slug, reverse=is_rev, include_bullets=True),
                        "html.parser",
                    )
                )
            else:
                cnt = len(home_grid.select(".showcase-card"))
                home_grid.append(
                    BeautifulSoup(
                        build_showcase_card_html(payload, target_slug, reverse=(cnt % 2 == 1), include_bullets=True),
                        "html.parser",
                    )
                )
        elif home_card:
            home_card.decompose()

        write_soup(home_path, home_soup)

    # 3. Sync case study page if it exists or requested
    sync_case_study_page(target_slug, payload)
    return {"status": "ok", "slug": target_slug, "message": f"Updated '{payload.title}' across HTML files."}


@app.delete("/api/projects/{slug}")
def delete_project(slug: str, delete_case_study: bool = False):
    removed = 0
    for path in (BASE_DIR / "work" / "index.html", BASE_DIR / "index.html"):
        if not path.exists():
            continue
        soup = read_soup(path)
        for card in soup.select(".showcase-grid .showcase-card"):
            if extract_slug_from_card(card) == slug:
                card.decompose()
                removed += 1
        write_soup(path, soup)

    if delete_case_study:
        case_dir = BASE_DIR / "work" / slug
        if case_dir.exists() and case_dir.is_dir():
            shutil.rmtree(case_dir)
            update_sitemap_for_slug(slug, add=False)

    if removed == 0:
        raise HTTPException(status_code=404, detail=f"Project '{slug}' not found.")
    return {"status": "ok", "message": f"Removed '{slug}' from portfolio HTML."}


# =============================================================================
# API Endpoints: Experience
# =============================================================================
def parse_exp_card(card: BeautifulSoup, idx: int) -> dict:
    org = card.select_one(".exp-org-name")
    role = card.select_one(".exp-role-text")
    badge = card.select_one(".exp-role-badge-row .badge")
    dates = card.select_one(".exp-dates")
    summary = card.select_one(".exp-body-text")

    badge_style = "independent"
    if badge:
        cls = badge.get("class", [])
        if "badge-intern" in cls:
            badge_style = "intern"
        elif "badge-client" in cls:
            badge_style = "client"

    pills = []
    external_label = None
    external_url = None
    meta_container = card.select_one(".exp-meta-pills")
    if meta_container:
        for child in meta_container.children:
            if getattr(child, "name", None) == "span" and "exp-meta-sep" not in child.get("class", []):
                pills.append(child.get_text(strip=True))
            elif getattr(child, "name", None) == "a":
                external_label = child.get_text(strip=True)
                external_url = child.get("href")

    bullets = [" ".join(li.get_text(" ", strip=True).split()) for li in card.select(".exp-bullet-points li")]
    return {
        "index": idx,
        "organization": org.get_text(strip=True) if org else "",
        "role": role.get_text(strip=True) if role else "",
        "badge": badge.get_text(strip=True) if badge else "",
        "badge_style": badge_style,
        "dates": dates.get_text(strip=True) if dates else "",
        "meta_pills": pills,
        "external_label": external_label,
        "external_url": external_url,
        "summary": " ".join(summary.get_text(" ", strip=True).split()) if summary else "",
        "bullets": bullets,
    }


def build_exp_card_html(e: ExperienceIn) -> str:
    badge_cls = {
        "intern": "badge-intern",
        "client": "badge-client",
    }.get(e.badge_style, "badge-independent")

    meta_parts = [f"<span>{html_lib.escape(p.strip())}</span>" for p in e.meta_pills if p.strip()]
    if e.external_url:
        lbl = html_lib.escape(e.external_label or e.external_url)
        meta_parts.append(
            f'<a href="{html_lib.escape(e.external_url)}" target="_blank" rel="noopener noreferrer">{lbl}</a>'
        )
    meta_html = '\n              <span class="exp-meta-sep">&bull;</span>\n              '.join(meta_parts)

    bullets_html = ""
    if e.bullets:
        lis = "\n".join(f"              <li>{html_lib.escape(b)}</li>" for b in e.bullets if b.strip())
        if lis:
            bullets_html = f'            <ul class="exp-bullet-points">\n{lis}\n            </ul>'

    return f"""          <article class="exp-card">
            <div class="exp-card-header">
              <div>
                <h2 class="exp-org-name">{html_lib.escape(e.organization)}</h2>
                <div class="exp-role-badge-row">
                  <span class="exp-role-text">{html_lib.escape(e.role)}</span>
                  <span class="badge {badge_cls}">{html_lib.escape(e.badge)}</span>
                </div>
              </div>
              <div class="exp-dates">{html_lib.escape(e.dates)}</div>
            </div>

            <div class="exp-meta-pills">
              {meta_html}
            </div>

            <p class="exp-body-text">
              {html_lib.escape(e.summary)}
            </p>
{bullets_html}
          </article>"""


@app.get("/api/experience")
def list_experience():
    soup = read_soup(BASE_DIR / "experience" / "index.html")
    cards = soup.select(".experience-timeline .exp-card")
    return {"experience": [parse_exp_card(c, i) for i, c in enumerate(cards)]}


@app.post("/api/experience")
def add_experience(payload: ExperienceIn):
    exp_path = BASE_DIR / "experience" / "index.html"
    soup = read_soup(exp_path)
    timeline = soup.select_one(".experience-timeline")
    if not timeline:
        raise HTTPException(status_code=500, detail="Could not find .experience-timeline in experience/index.html")
    frag = BeautifulSoup(build_exp_card_html(payload), "html.parser")
    if payload.position == "bottom":
        timeline.append(frag)
    else:
        timeline.insert(0, frag)
    write_soup(exp_path, soup)
    return {"status": "ok", "message": f"Added experience '{payload.organization}' to experience/index.html."}


@app.put("/api/experience/{index}")
def update_experience(index: int, payload: ExperienceIn):
    exp_path = BASE_DIR / "experience" / "index.html"
    soup = read_soup(exp_path)
    cards = soup.select(".experience-timeline .exp-card")
    if index < 0 or index >= len(cards):
        raise HTTPException(status_code=404, detail="Experience index out of range.")
    frag = BeautifulSoup(build_exp_card_html(payload), "html.parser")
    cards[index].replace_with(frag)
    write_soup(exp_path, soup)
    return {"status": "ok", "message": f"Updated experience '{payload.organization}'."}


@app.delete("/api/experience/{index}")
def delete_experience(index: int):
    exp_path = BASE_DIR / "experience" / "index.html"
    soup = read_soup(exp_path)
    cards = soup.select(".experience-timeline .exp-card")
    if index < 0 or index >= len(cards):
        raise HTTPException(status_code=404, detail="Experience index out of range.")
    cards[index].decompose()
    write_soup(exp_path, soup)
    return {"status": "ok", "message": "Removed experience entry from experience/index.html."}


# =============================================================================
# API Endpoints: About
# =============================================================================
@app.get("/api/about")
def get_about():
    soup = read_soup(BASE_DIR / "about" / "index.html")
    heading = soup.select_one(".about-narrative-content h1.hero-heading")
    paras = [
        " ".join(p.get_text(" ", strip=True).split())
        for p in soup.select(".about-narrative-content > p")
    ]
    tech_stack = [t.get_text(strip=True) for t in soup.select(".about-sidebar .tech-pills-row .tech-pill")]
    facts = []
    for item in soup.select(".about-quick-facts .about-fact-item"):
        spans = item.find_all(["span", "strong", "a"])
        if len(spans) >= 2:
            val_el = spans[1]
            facts.append({
                "label": spans[0].get_text(strip=True),
                "value": val_el.get_text(strip=True),
                "href": val_el.get("href") if val_el.name == "a" else None,
            })
    return {
        "heading": heading.get_text(strip=True) if heading else "",
        "paragraphs": paras,
        "tech_stack": tech_stack,
        "facts": facts,
    }


@app.put("/api/about")
def update_about(payload: AboutUpdateIn):
    about_path = BASE_DIR / "about" / "index.html"
    soup = read_soup(about_path)
    heading = soup.select_one(".about-narrative-content h1.hero-heading")
    if heading:
        heading.string = payload.heading.strip()

    existing_paras = soup.select(".about-narrative-content > p")
    for idx, text in enumerate(payload.paragraphs):
        if idx < len(existing_paras) and text.strip():
            existing_paras[idx].string = text.strip()

    pills_row = soup.select_one(".about-sidebar .tech-pills-row")
    if pills_row and payload.tech_stack:
        pills_row.clear()
        for tech in payload.tech_stack:
            if tech.strip():
                span = soup.new_tag("span", attrs={"class": "tech-pill"})
                span.string = tech.strip()
                pills_row.append(span)

    facts_box = soup.select_one(".about-quick-facts")
    if facts_box and payload.facts:
        facts_box.clear()
        for f in payload.facts:
            row = soup.new_tag("div", attrs={"class": "about-fact-item"})
            lbl = soup.new_tag("span")
            lbl.string = f.label.strip()
            row.append(lbl)
            if f.href:
                val = soup.new_tag("a", href=f.href.strip(), target="_blank", rel="noopener noreferrer")
            else:
                val = soup.new_tag("span")
            val.string = f.value.strip()
            row.append(val)
            facts_box.append(row)

    write_soup(about_path, soup)
    return {"status": "ok", "message": "Updated about/index.html."}


# =============================================================================
# API Endpoints: Contact & Global Header/Footer
# =============================================================================
@app.get("/api/contact")
def get_contact():
    soup = read_soup(BASE_DIR / "contact" / "index.html")
    email_link = soup.select_one(".contact-email-link")
    note = soup.select_one(".contact-primary-note")
    cards = soup.select(".contact-secondary-grid .contact-channel-card")

    def card_info(idx: int):
        if idx >= len(cards):
            return ("", "")
        href = cards[idx].get("href", "")
        handle = cards[idx].select_one(".channel-card-handle")
        return (href, handle.get_text(strip=True) if handle else "")

    li_url, li_handle = card_info(0)
    gh_url, gh_handle = card_info(1)
    mfn_url, mfn_handle = card_info(2)

    meta_spans = soup.select(".contact-meta-bar span")
    loc = meta_spans[0].get_text(strip=True) if len(meta_spans) > 0 else ""
    avail = meta_spans[1].get_text(strip=True) if len(meta_spans) > 1 else ""

    return {
        "email": email_link.get_text(strip=True) if email_link else "",
        "primary_note": " ".join(note.get_text(" ", strip=True).split()) if note else "",
        "linkedin_url": li_url,
        "linkedin_handle": li_handle,
        "github_url": gh_url,
        "github_handle": gh_handle,
        "madefornothing_url": mfn_url,
        "madefornothing_handle": mfn_handle,
        "location_text": loc,
        "availability_text": avail,
    }


@app.put("/api/contact")
def update_contact(payload: ContactUpdateIn):
    contact_path = BASE_DIR / "contact" / "index.html"
    soup = read_soup(contact_path)
    email = payload.email.strip()

    email_link = soup.select_one(".contact-email-link")
    if email_link:
        email_link["href"] = f"mailto:{email}"
        email_link["title"] = f"Send email to {email}"
        email_link.string = email

    for a in soup.select(".contact-email-actions a[href^='mailto:']"):
        a["href"] = f"mailto:{email}"

    copy_btn = soup.select_one("#copy-email-btn")
    if copy_btn:
        copy_btn["data-email"] = email

    note = soup.select_one(".contact-primary-note")
    if note:
        note.string = payload.primary_note.strip()

    cards = soup.select(".contact-secondary-grid .contact-channel-card")
    updates = [
        (payload.linkedin_url, payload.linkedin_handle),
        (payload.github_url, payload.github_handle),
        (payload.madefornothing_url, payload.madefornothing_handle),
    ]
    for idx, (url, handle) in enumerate(updates):
        if idx < len(cards):
            cards[idx]["href"] = url.strip()
            h_el = cards[idx].select_one(".channel-card-handle")
            if h_el:
                h_el.string = handle.strip()

    meta_spans = soup.select(".contact-meta-bar span")
    if len(meta_spans) >= 1:
        meta_spans[0].string = payload.location_text.strip()
    if len(meta_spans) >= 2:
        meta_spans[1].string = payload.availability_text.strip()

    write_soup(contact_path, soup)

    for html_file in BASE_DIR.glob("**/*.html"):
        s = read_soup(html_file)
        changed = False
        for a in s.select("a[href^='mailto:']"):
            a["href"] = f"mailto:{email}"
            if "@" in a.get_text():
                a.string = email
            changed = True
        if changed:
            write_soup(html_file, s)

    return {"status": "ok", "message": "Contact details & mailto links updated across all HTML files."}


@app.get("/api/global")
def get_global():
    soup = read_soup(BASE_DIR / "index.html")
    brand = soup.select_one(".brand-title span:last-child")
    footer_div = soup.select_one(".footer-inner > div")
    return {
        "brand_name": brand.get_text(strip=True) if brand else "Nirvish Patel",
        "footer_text": " ".join(footer_div.get_text(" ", strip=True).split()) if footer_div else "",
    }


@app.put("/api/global")
def update_global(payload: GlobalSiteIn):
    count = 0
    for html_file in BASE_DIR.glob("**/*.html"):
        if html_file.name == "404.html":
            continue
        soup = read_soup(html_file)
        changed = False
        brand = soup.select_one(".brand-title span:last-child")
        if brand:
            brand.string = payload.brand_name.strip()
            changed = True
        footer_div = soup.select_one(".footer-inner > div")
        if footer_div:
            footer_div.string = payload.footer_text.strip()
            changed = True
        if changed:
            write_soup(html_file, soup)
            count += 1
    return {"status": "ok", "message": f"Updated brand & footer across {count} HTML pages."}


# =============================================================================
# API Endpoints: Pages SEO, Custom Blocks & Raw HTML Editor
# =============================================================================
@app.get("/api/pages")
def list_pages():
    pages = []
    for p in sorted(BASE_DIR.glob("**/*.html")):
        rel = p.relative_to(BASE_DIR).as_posix()
        soup = read_soup(p)
        title = soup.title.get_text(strip=True) if soup.title else ""
        desc_tag = soup.find("meta", attrs={"name": "description"})
        desc = desc_tag.get("content", "") if desc_tag else ""
        custom_blocks = [
            {
                "id": sec.get("data-custom-block", ""),
                "label": sec.select_one(".section-label").get_text(strip=True) if sec.select_one(".section-label") else "",
                "heading": sec.select_one(".section-title").get_text(strip=True) if sec.select_one(".section-title") else "",
            }
            for sec in soup.select("section[data-custom-block]")
        ]
        pages.append({"path": rel, "title": title, "description": desc, "custom_blocks": custom_blocks})
    return {"pages": pages}


@app.put("/api/pages/seo")
def update_page_seo(payload: PageSeoIn):
    target = safe_html_path(payload.page_path)
    soup = read_soup(target)
    if soup.title:
        soup.title.string = payload.title.strip()
    desc_tag = soup.find("meta", attrs={"name": "description"})
    if desc_tag:
        desc_tag["content"] = payload.description.strip()
    write_soup(target, soup)
    return {"status": "ok", "message": f"Updated SEO metadata for {payload.page_path}."}


@app.get("/api/pages/raw")
def get_raw_html(page_path: str):
    target = safe_html_path(page_path)
    return {"page_path": page_path, "html_content": target.read_text(encoding="utf-8")}


@app.put("/api/pages/raw")
def save_raw_html(payload: RawHtmlIn):
    target = safe_html_path(payload.page_path)
    target.write_text(payload.html_content, encoding="utf-8")
    return {"status": "ok", "message": f"Saved raw HTML to {payload.page_path}."}


@app.post("/api/custom-block")
def add_custom_block(payload: CustomBlockIn):
    target = safe_html_path(payload.page_path)
    soup = read_soup(target)
    main_el = soup.find("main")
    if not main_el:
        raise HTTPException(status_code=500, detail="Page has no <main> container.")

    block_id = slugify(payload.block_id or payload.heading)
    section_html = f"""    <section class="section-padding-sm" data-custom-block="{html_lib.escape(block_id)}">
      <div class="container">
        <div style="background-color: var(--bg-surface); border: 1px solid var(--border); border-radius: var(--radius-lg); padding: clamp(1.5rem, 3vw, 2.5rem);">
          <span class="section-label">{html_lib.escape(payload.label)}</span>
          <h2 class="section-title" style="margin-bottom: 1rem;">{html_lib.escape(payload.heading)}</h2>
          <div class="case-prose-block" style="margin-bottom: 0;">
            {payload.body_html}
          </div>
        </div>
      </div>
    </section>"""

    existing = main_el.select_one(f'section[data-custom-block="{block_id}"]')
    frag = BeautifulSoup(section_html, "html.parser")
    if existing:
        existing.replace_with(frag)
    else:
        main_el.append(frag)

    write_soup(target, soup)
    return {"status": "ok", "block_id": block_id, "message": f"Added custom section to {payload.page_path}."}


@app.delete("/api/custom-block")
def delete_custom_block(page_path: str, block_id: str):
    target = safe_html_path(page_path)
    soup = read_soup(target)
    existing = soup.select_one(f'section[data-custom-block="{block_id}"]')
    if not existing:
        raise HTTPException(status_code=404, detail="Custom block not found.")
    existing.decompose()
    write_soup(target, soup)
    return {"status": "ok", "message": f"Removed custom block '{block_id}' from {page_path}."}


# =============================================================================
# Built-In Mobile-Friendly Full-Control Dashboard (/dashboard)
# =============================================================================
DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Portfolio Control Dashboard • Nirvish Patel</title>
  <link rel="icon" type="image/svg+xml" href="/favicon.svg">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Instrument+Serif:ital@0;1&family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
  <style>
    :root {
      --bg: #f3f1eb;
      --bg-surface: #faf8f3;
      --bg-subtle: #ebe7de;
      --text: #161615;
      --text-muted: #5c594f;
      --text-dim: #8a857a;
      --border: #ddd8cc;
      --accent: #3e5348;
      --accent-hover: #2d3e35;
      --danger: #a63d3d;
      --radius: 6px;
      --radius-lg: 10px;
      --font-sans: "Inter", system-ui, sans-serif;
      --font-serif: "Instrument Serif", Georgia, serif;
      --font-mono: "JetBrains Mono", monospace;
    }
    [data-theme="dark"] {
      --bg: #161615;
      --bg-surface: #1d1c1a;
      --bg-subtle: #242320;
      --text: #eae6dc;
      --text-muted: #aaa496;
      --text-dim: #736e62;
      --border: #2e2c28;
      --accent: #7fb397;
      --accent-hover: #9bc9b0;
      --danger: #e06c6c;
    }
    *, *::before, *::after { box-sizing: border-box; }
    body {
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font-family: var(--font-sans);
      line-height: 1.55;
      -webkit-font-smoothing: antialiased;
    }
    .topbar {
      position: sticky;
      top: 0;
      z-index: 50;
      background: var(--bg);
      border-bottom: 1px solid var(--border);
      padding: 0.75rem 1rem;
    }
    .topbar-inner {
      max-width: 1140px;
      margin: 0 auto;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 0.75rem;
      flex-wrap: wrap;
    }
    .brand {
      display: flex;
      align-items: center;
      gap: 0.55rem;
      font-family: var(--font-serif);
      font-size: 1.35rem;
    }
    .brand-tag {
      font-family: var(--font-mono);
      font-size: 0.7rem;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      padding: 0.2rem 0.45rem;
      border: 1px solid var(--border);
      border-radius: 4px;
      color: var(--accent);
      background: var(--bg-surface);
    }
    .top-actions { display: flex; align-items: center; gap: 0.5rem; }
    .btn {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 0.4rem;
      font-family: var(--font-sans);
      font-size: 0.86rem;
      font-weight: 500;
      padding: 0.55rem 0.95rem;
      min-height: 40px;
      border-radius: var(--radius);
      border: 1px solid var(--border);
      background: var(--bg-surface);
      color: var(--text);
      text-decoration: none;
      cursor: pointer;
    }
    .btn:hover { background: var(--bg-subtle); }
    .btn-primary {
      background: var(--accent);
      border-color: var(--accent);
      color: #faf8f3;
    }
    [data-theme="dark"] .btn-primary { color: #161615; }
    .btn-primary:hover { background: var(--accent-hover); }
    .btn-danger { color: var(--danger); border-color: var(--danger); background: transparent; }
    .btn-danger:hover { background: rgba(166, 61, 61, 0.1); }

    .tabs-bar {
      max-width: 1140px;
      margin: 0 auto;
      padding: 0.75rem 1rem 0;
      display: flex;
      gap: 0.4rem;
      overflow-x: auto;
      -webkit-overflow-scrolling: touch;
      border-bottom: 1px solid var(--border);
    }
    .tab-btn {
      padding: 0.6rem 0.95rem;
      min-height: 42px;
      border: 1px solid transparent;
      border-bottom: none;
      border-radius: var(--radius) var(--radius) 0 0;
      background: transparent;
      color: var(--text-muted);
      font-family: var(--font-mono);
      font-size: 0.8rem;
      white-space: nowrap;
      cursor: pointer;
    }
    .tab-btn.active {
      background: var(--bg-surface);
      color: var(--text);
      border-color: var(--border);
      font-weight: 600;
    }
    .container { max-width: 1140px; margin: 0 auto; padding: 1.5rem 1rem 4rem; }
    .panel { display: none; }
    .panel.active { display: block; }
    .grid-2 { display: grid; grid-template-columns: 1.15fr 0.85fr; gap: 1.5rem; align-items: start; }
    @media (max-width: 880px) { .grid-2 { grid-template-columns: 1fr; } }

    .card {
      background: var(--bg-surface);
      border: 1px solid var(--border);
      border-radius: var(--radius-lg);
      padding: 1.25rem;
      margin-bottom: 1.25rem;
    }
    .card-title { font-family: var(--font-serif); font-size: 1.45rem; margin: 0 0 0.35rem; }
    .card-sub { font-size: 0.88rem; color: var(--text-muted); margin: 0 0 1.1rem; }
    .form-group { margin-bottom: 0.95rem; }
    label {
      display: block;
      font-family: var(--font-mono);
      font-size: 0.73rem;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--text-muted);
      margin-bottom: 0.3rem;
    }
    input[type="text"], input[type="email"], input[type="url"], select, textarea {
      width: 100%;
      padding: 0.65rem 0.75rem;
      min-height: 44px;
      border: 1px solid var(--border);
      border-radius: var(--radius);
      background: var(--bg);
      color: var(--text);
      font-family: var(--font-sans);
      font-size: 0.92rem;
    }
    textarea { min-height: 88px; resize: vertical; line-height: 1.5; }
    textarea.code-area { font-family: var(--font-mono); font-size: 0.8rem; min-height: 300px; }
    .row-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 0.85rem; }
    @media (max-width: 560px) { .row-2 { grid-template-columns: 1fr; } }
    .check-row { display: flex; align-items: center; gap: 0.55rem; margin: 0.45rem 0; font-size: 0.9rem; }
    .check-row input { width: 18px; height: 18px; accent-color: var(--accent); }
    .item-list { display: flex; flex-direction: column; gap: 0.85rem; }
    .list-item {
      background: var(--bg);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 1rem;
      display: flex;
      flex-direction: column;
      gap: 0.45rem;
    }
    .list-item-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 0.75rem; flex-wrap: wrap; }
    .list-item-title { font-weight: 600; font-size: 1rem; }
    .list-item-meta { font-family: var(--font-mono); font-size: 0.74rem; color: var(--text-dim); }
    .list-item-actions { display: flex; gap: 0.5rem; flex-wrap: wrap; margin-top: 0.25rem; }
    .btn-row { display: flex; gap: 0.6rem; flex-wrap: wrap; margin-top: 1rem; }
    .toast {
      position: fixed; bottom: 1.25rem; right: 1.25rem; left: 1.25rem; max-width: 440px; margin-left: auto;
      background: var(--text); color: var(--bg); padding: 0.85rem 1.1rem; border-radius: var(--radius);
      font-family: var(--font-mono); font-size: 0.82rem; z-index: 999;
      opacity: 0; transform: translateY(10px); pointer-events: none; transition: opacity 0.2s ease, transform 0.2s ease;
    }
    .toast.show { opacity: 1; transform: translateY(0); }
  </style>
  <script>
    (function() {
      try {
        var saved = localStorage.getItem('nirvish_theme_preference');
        var theme = saved || (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
        if (theme === 'dark') document.documentElement.setAttribute('data-theme', 'dark');
      } catch (e) {}
    })();
  </script>
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <div class="brand">
        <span>Nirvish Patel</span>
        <span class="brand-tag">Full Editor</span>
      </div>
      <div class="top-actions">
        <button id="dash-theme-btn" class="btn" type="button">Theme</button>
        <a href="/" target="_blank" class="btn btn-primary">View Live Site ↗</a>
      </div>
    </div>
  </header>

  <nav class="tabs-bar" aria-label="Dashboard Sections">
    <button class="tab-btn active" data-tab="projects">Projects</button>
    <button class="tab-btn" data-tab="experience">Experience</button>
    <button class="tab-btn" data-tab="hero">Home &amp; Hero</button>
    <button class="tab-btn" data-tab="about">About</button>
    <button class="tab-btn" data-tab="contact">Contact &amp; Global</button>
    <button class="tab-btn" data-tab="custom">Pages, SEO &amp; HTML</button>
  </nav>

  <main class="container">
    <!-- PROJECTS TAB -->
    <section id="tab-projects" class="panel active">
      <div class="grid-2">
        <div class="card">
          <h2 class="card-title" id="proj-form-heading">Add New Project</h2>
          <p class="card-sub">Edit any existing project or publish a new one directly to HTML.</p>
          <form id="project-form">
            <input type="hidden" id="p-editing-slug" value="">
            <div class="row-2">
              <div class="form-group">
                <label>Project Title *</label>
                <input type="text" id="p-title" required placeholder="e.g. Neural Notes Engine">
              </div>
              <div class="form-group">
                <label>URL Slug (optional)</label>
                <input type="text" id="p-slug" placeholder="auto-generated-from-title">
              </div>
            </div>
            <div class="row-2">
              <div class="form-group">
                <label>Section</label>
                <select id="p-category">
                  <option value="selected">Selected Work</option>
                  <option value="other">Other Work</option>
                </select>
              </div>
              <div class="form-group">
                <label>Badge Style</label>
                <select id="p-badge-style">
                  <option value="independent">Independent System</option>
                  <option value="client">Paid Client Project</option>
                  <option value="intern">Prototype / Experiment</option>
                </select>
              </div>
            </div>
            <div class="row-2">
              <div class="form-group">
                <label>Primary Badge Label</label>
                <input type="text" id="p-badge1" value="Independent System">
              </div>
              <div class="form-group">
                <label>Secondary Badge / Year</label>
                <input type="text" id="p-badge2" value="2026">
              </div>
            </div>
            <div class="form-group">
              <label>Short Description *</label>
              <textarea id="p-desc" required></textarea>
            </div>
            <div class="form-group">
              <label>Key Highlights (one per line)</label>
              <textarea id="p-bullets" placeholder="FastAPI async pipeline&#10;Dockerized deployment"></textarea>
            </div>
            <div class="form-group">
              <label>Technologies (comma-separated)</label>
              <input type="text" id="p-tech" placeholder="Python, FastAPI, Docker">
            </div>
            <div class="row-2">
              <div class="form-group">
                <label>Live Website URL</label>
                <input type="url" id="p-live" placeholder="https://...">
              </div>
              <div class="form-group">
                <label>GitHub URL</label>
                <input type="url" id="p-github" placeholder="https://github.com/nirvishpatel47/...">
              </div>
            </div>
            <div class="row-2">
              <div class="form-group">
                <label>Video Demo URL (optional)</label>
                <input type="url" id="p-video" placeholder="https://youtube.com/...">
              </div>
              <div class="form-group">
                <label>Mockup Window Title</label>
                <input type="text" id="p-mockup-title" placeholder="e.g. project-name.app">
              </div>
            </div>
            <div class="form-group">
              <label>Mockup Preview Lines (TAG: text, one per line)</label>
              <textarea id="p-mockup-lines" placeholder="SECTOR: AI &amp; Retrieval&#10;STACK: FastAPI • Qdrant • Gemini"></textarea>
            </div>
            <label class="check-row"><input type="checkbox" id="p-home" checked> Feature on Homepage (<code>index.html</code>)</label>
            <label class="check-row"><input type="checkbox" id="p-case" checked> Create / Sync Case Study Page (<code>/work/&lt;slug&gt;/</code>)</label>
            <div class="btn-row">
              <button type="submit" id="p-submit-btn" class="btn btn-primary" style="flex:1;">Publish Project to HTML</button>
              <button type="button" id="p-cancel-btn" class="btn" style="display:none;">Cancel Edit</button>
            </div>
          </form>
        </div>

        <div class="card">
          <h2 class="card-title">All Projects</h2>
          <p class="card-sub">Click <strong>Edit</strong> to modify any title, live URL, GitHub link, mockup, or description.</p>
          <div id="projects-list" class="item-list">Loading...</div>
        </div>
      </div>
    </section>

    <!-- EXPERIENCE TAB -->
    <section id="tab-experience" class="panel">
      <div class="grid-2">
        <div class="card">
          <h2 class="card-title" id="exp-form-heading">Add Experience Entry</h2>
          <p class="card-sub">Add or edit entries directly in <code>experience/index.html</code>.</p>
          <form id="exp-form">
            <input type="hidden" id="e-editing-idx" value="">
            <div class="row-2">
              <div class="form-group">
                <label>Organization / Project *</label>
                <input type="text" id="e-org" required>
              </div>
              <div class="form-group">
                <label>Role *</label>
                <input type="text" id="e-role" required>
              </div>
            </div>
            <div class="row-2">
              <div class="form-group">
                <label>Badge Label</label>
                <input type="text" id="e-badge" value="Independent">
              </div>
              <div class="form-group">
                <label>Badge Style</label>
                <select id="e-badge-style">
                  <option value="independent">Independent</option>
                  <option value="intern">Internship</option>
                  <option value="client">Client Work</option>
                </select>
              </div>
            </div>
            <div class="row-2">
              <div class="form-group">
                <label>Dates *</label>
                <input type="text" id="e-dates" required>
              </div>
              <div class="form-group">
                <label>Insert Position (New Only)</label>
                <select id="e-pos">
                  <option value="top">Top of Timeline</option>
                  <option value="bottom">Bottom of Timeline</option>
                </select>
              </div>
            </div>
            <div class="form-group">
              <label>Location / Meta Pills (comma-separated)</label>
              <input type="text" id="e-pills" value="Remote, Gandhinagar, Gujarat">
            </div>
            <div class="row-2">
              <div class="form-group">
                <label>External Link Label (optional)</label>
                <input type="text" id="e-ext-label" placeholder="e.g. madefornothing.com">
              </div>
              <div class="form-group">
                <label>External Link URL (optional)</label>
                <input type="url" id="e-ext-url" placeholder="https://...">
              </div>
            </div>
            <div class="form-group">
              <label>Summary *</label>
              <textarea id="e-summary" required></textarea>
            </div>
            <div class="form-group">
              <label>Bullet Points (one per line)</label>
              <textarea id="e-bullets"></textarea>
            </div>
            <div class="btn-row">
              <button type="submit" id="e-submit-btn" class="btn btn-primary" style="flex:1;">Add Experience to HTML</button>
              <button type="button" id="e-cancel-btn" class="btn" style="display:none;">Cancel Edit</button>
            </div>
          </form>
        </div>

        <div class="card">
          <h2 class="card-title">Current Timeline</h2>
          <p class="card-sub">Click <strong>Edit</strong> to modify any role, date, link, or bullet points.</p>
          <div id="exp-list" class="item-list">Loading...</div>
        </div>
      </div>
    </section>

    <!-- HERO & HOME TAB -->
    <section id="tab-hero" class="panel">
      <div class="card" style="max-width: 860px;">
        <h2 class="card-title">Homepage Hero, Links &amp; Section Headings</h2>
        <p class="card-sub">Edit every heading, button, social link, status card, and callout in <code>index.html</code>.</p>
        <form id="hero-form">
          <div class="form-group"><label>Eyebrow Label</label><input type="text" id="h-eyebrow" required></div>
          <div class="form-group"><label>Main Heading</label><input type="text" id="h-heading" required></div>
          <div class="form-group"><label>Introduction Paragraph</label><textarea id="h-intro" required></textarea></div>
          <div class="row-2">
            <div class="form-group"><label>Primary CTA Label</label><input type="text" id="h-cta1-lbl"></div>
            <div class="form-group"><label>Primary CTA Link</label><input type="text" id="h-cta1-href"></div>
          </div>
          <div class="row-2">
            <div class="form-group"><label>Secondary CTA Label</label><input type="text" id="h-cta2-lbl"></div>
            <div class="form-group"><label>Secondary CTA Link</label><input type="text" id="h-cta2-href"></div>
          </div>
          <div class="row-2">
            <div class="form-group"><label>Hero GitHub URL</label><input type="url" id="h-gh"></div>
            <div class="form-group"><label>Hero LinkedIn URL</label><input type="url" id="h-li"></div>
          </div>
          <div class="form-group"><label>Hero MadeForNothing URL</label><input type="url" id="h-mfn"></div>
          <div id="h-status-container"></div>
          <hr style="border:none;border-top:1px solid var(--border);margin:1.25rem 0;">
          <div class="row-2">
            <div class="form-group"><label>Projects Section Label</label><input type="text" id="h-proj-lbl"></div>
            <div class="form-group"><label>Projects Section Heading</label><input type="text" id="h-proj-title"></div>
          </div>
          <div class="form-group"><label>Projects Section Description</label><input type="text" id="h-proj-desc"></div>
          <hr style="border:none;border-top:1px solid var(--border);margin:1.25rem 0;">
          <div class="row-2">
            <div class="form-group"><label>Callout Label</label><input type="text" id="h-call-lbl"></div>
            <div class="form-group"><label>Callout Heading</label><input type="text" id="h-call-head"></div>
          </div>
          <div class="form-group"><label>Callout Lead Text</label><textarea id="h-call-lead"></textarea></div>
          <div class="row-2">
            <div class="form-group"><label>Callout Button Label</label><input type="text" id="h-call-btn-lbl"></div>
            <div class="form-group"><label>Callout Button Link</label><input type="text" id="h-call-btn-href"></div>
          </div>
          <button type="submit" class="btn btn-primary">Save All Homepage Changes</button>
        </form>
      </div>
    </section>

    <!-- ABOUT TAB -->
    <section id="tab-about" class="panel">
      <div class="card" style="max-width: 860px;">
        <h2 class="card-title">About Page Content &amp; Quick Facts</h2>
        <p class="card-sub">Directly updates <code>about/index.html</code>.</p>
        <form id="about-form">
          <div class="form-group"><label>Page Heading</label><input type="text" id="a-heading" required></div>
          <div id="a-paras-container"></div>
          <div class="form-group"><label>Verified Technologies (comma-separated)</label><input type="text" id="a-tech"></div>
          <div id="a-facts-container"></div>
          <button type="submit" class="btn btn-primary">Save About Page</button>
        </form>
      </div>
    </section>

    <!-- CONTACT & GLOBAL TAB -->
    <section id="tab-contact" class="panel">
      <div class="grid-2">
        <div class="card">
          <h2 class="card-title">Contact &amp; Social Links</h2>
          <p class="card-sub">Updates <code>contact/index.html</code> and syncs all <code>mailto:</code> links site-wide.</p>
          <form id="contact-form">
            <div class="form-group"><label>Primary Email</label><input type="email" id="c-email" required></div>
            <div class="form-group"><label>Primary Card Note</label><input type="text" id="c-note" required></div>
            <div class="row-2">
              <div class="form-group"><label>LinkedIn URL</label><input type="url" id="c-li-url" required></div>
              <div class="form-group"><label>LinkedIn Handle</label><input type="text" id="c-li-handle" required></div>
            </div>
            <div class="row-2">
              <div class="form-group"><label>GitHub URL</label><input type="url" id="c-gh-url" required></div>
              <div class="form-group"><label>GitHub Handle</label><input type="text" id="c-gh-handle" required></div>
            </div>
            <div class="row-2">
              <div class="form-group"><label>MadeForNothing URL</label><input type="url" id="c-mfn-url" required></div>
              <div class="form-group"><label>MadeForNothing Handle</label><input type="text" id="c-mfn-handle" required></div>
            </div>
            <div class="row-2">
              <div class="form-group"><label>Location Text</label><input type="text" id="c-loc" required></div>
              <div class="form-group"><label>Availability Text</label><input type="text" id="c-avail" required></div>
            </div>
            <button type="submit" class="btn btn-primary">Save Contact Details</button>
          </form>
        </div>

        <div class="card">
          <h2 class="card-title">Global Header Brand &amp; Footer</h2>
          <p class="card-sub">Updates header brand text and footer text across every HTML page at once.</p>
          <form id="global-form">
            <div class="form-group"><label>Header Brand Name</label><input type="text" id="g-brand" required></div>
            <div class="form-group"><label>Footer Copyright / Info Line</label><input type="text" id="g-footer" required></div>
            <button type="submit" class="btn btn-primary">Update All Pages</button>
          </form>
        </div>
      </div>
    </section>

    <!-- PAGES, SEO, CUSTOM BLOCKS & RAW HTML TAB -->
    <section id="tab-custom" class="panel">
      <div class="grid-2">
        <div class="card">
          <h2 class="card-title">Add Custom Section to Any Page</h2>
          <p class="card-sub">Inject a styled section into any HTML page.</p>
          <form id="custom-block-form">
            <div class="row-2">
              <div class="form-group"><label>Target Page</label><select id="cb-page"></select></div>
              <div class="form-group"><label>Section Label</label><input type="text" id="cb-label" value="Update"></div>
            </div>
            <div class="form-group"><label>Section Heading *</label><input type="text" id="cb-heading" required></div>
            <div class="form-group"><label>Content (HTML or Text) *</label><textarea id="cb-body" required></textarea></div>
            <button type="submit" class="btn btn-primary" style="width:100%;">Inject Section into HTML</button>
          </form>
        </div>

        <div class="card">
          <h2 class="card-title">Page SEO Metadata &amp; Custom Blocks</h2>
          <p class="card-sub">Edit page title, description, or remove custom blocks.</p>
          <form id="seo-form">
            <div class="form-group"><label>Select Page</label><select id="seo-page"></select></div>
            <div class="form-group"><label>Page Title</label><input type="text" id="seo-title" required></div>
            <div class="form-group"><label>Meta Description</label><textarea id="seo-desc" required></textarea></div>
            <button type="submit" class="btn btn-primary">Update Page SEO</button>
          </form>
          <div id="custom-blocks-list" class="item-list" style="margin-top: 1.15rem;"></div>
        </div>
      </div>

      <div class="card">
        <h2 class="card-title">Direct Raw HTML Editor (Any Page)</h2>
        <p class="card-sub">Need to tweak any line in any HTML file directly? Load, edit, and save straight to disk.</p>
        <div class="row-2" style="align-items:end;margin-bottom:0.85rem;">
          <div class="form-group" style="margin-bottom:0;"><label>Choose HTML File</label><select id="raw-page"></select></div>
          <button type="button" id="raw-load-btn" class="btn">Load HTML</button>
        </div>
        <div class="form-group"><textarea id="raw-html-area" class="code-area"></textarea></div>
        <button type="button" id="raw-save-btn" class="btn btn-primary">Save Raw HTML to Disk</button>
      </div>
    </section>
  </main>

  <div id="toast" class="toast" role="status" aria-live="polite"></div>

  <script>
    const toastEl = document.getElementById('toast');
    let toastTimer = null;
    function toast(msg) {
      toastEl.textContent = msg;
      toastEl.classList.add('show');
      clearTimeout(toastTimer);
      toastTimer = setTimeout(() => toastEl.classList.remove('show'), 3000);
    }

    document.getElementById('dash-theme-btn').addEventListener('click', () => {
      const isDark = document.documentElement.getAttribute('data-theme') === 'dark';
      const next = isDark ? 'light' : 'dark';
      localStorage.setItem('nirvish_theme_preference', next);
      if (next === 'dark') document.documentElement.setAttribute('data-theme', 'dark');
      else document.documentElement.removeAttribute('data-theme');
    });

    document.querySelectorAll('.tab-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
        document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
        btn.classList.add('active');
        document.getElementById('tab-' + btn.dataset.tab).classList.add('active');
      });
    });

    async function api(url, opts = {}) {
      const res = await fetch(url, { headers: { 'Content-Type': 'application/json' }, ...opts });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Request failed');
      return data;
    }

    // ---------------- PROJECTS ----------------
    let projectsCache = [];
    function resetProjectForm() {
      document.getElementById('project-form').reset();
      document.getElementById('p-editing-slug').value = '';
      document.getElementById('proj-form-heading').textContent = 'Add New Project';
      document.getElementById('p-submit-btn').textContent = 'Publish Project to HTML';
      document.getElementById('p-cancel-btn').style.display = 'none';
      document.getElementById('p-slug').readOnly = false;
    }
    document.getElementById('p-cancel-btn').addEventListener('click', resetProjectForm);

    window.editProject = function(slug) {
      const p = projectsCache.find(x => x.slug === slug);
      if (!p) return;
      document.getElementById('p-editing-slug').value = p.slug;
      document.getElementById('p-title').value = p.title;
      document.getElementById('p-slug').value = p.slug;
      document.getElementById('p-slug').readOnly = true;
      document.getElementById('p-category').value = p.category;
      document.getElementById('p-badge-style').value = p.badge_primary_style || 'independent';
      document.getElementById('p-badge1').value = p.badge_primary;
      document.getElementById('p-badge2').value = p.badge_secondary;
      document.getElementById('p-desc').value = p.description;
      document.getElementById('p-bullets').value = (p.bullets || []).join('\\n');
      document.getElementById('p-tech').value = (p.tech_stack || []).join(', ');
      document.getElementById('p-live').value = p.live_url || '';
      document.getElementById('p-github').value = p.github_url || '';
      document.getElementById('p-video').value = p.video_url || '';
      document.getElementById('p-mockup-title').value = p.mockup_title || '';
      document.getElementById('p-mockup-lines').value = (p.mockup_lines || []).map(l => `${l.tag}: ${l.text}`).join('\\n');
      document.getElementById('p-home').checked = !!p.feature_on_home;
      document.getElementById('p-case').checked = !!p.has_case_study;
      document.getElementById('proj-form-heading').textContent = 'Edit Project: ' + p.title;
      document.getElementById('p-submit-btn').textContent = 'Save Project Changes';
      document.getElementById('p-cancel-btn').style.display = 'inline-flex';
      window.scrollTo({ top: 0, behavior: 'smooth' });
    };

    async function loadProjects() {
      const data = await api('/api/projects');
      projectsCache = data.projects;
      const box = document.getElementById('projects-list');
      box.innerHTML = projectsCache.map(p => `
        <div class="list-item">
          <div class="list-item-head">
            <div>
              <div class="list-item-title">${p.title}</div>
              <div class="list-item-meta">${p.category.toUpperCase()} • /work/${p.slug}/ ${p.feature_on_home ? '• On Home' : ''}</div>
            </div>
            <span class="brand-tag">${p.badge_primary}</span>
          </div>
          <div style="font-size:0.85rem;color:var(--text-muted);">${p.description}</div>
          <div class="list-item-actions">
            <button class="btn" onclick="editProject('${p.slug}')">Edit</button>
            ${p.has_case_study ? `<a href="/work/${p.slug}/" target="_blank" class="btn">Case Study ↗</a>` : ''}
            ${p.live_url ? `<a href="${p.live_url}" target="_blank" class="btn">Live ↗</a>` : ''}
            <button class="btn btn-danger" onclick="removeProject('${p.slug}')">Delete</button>
          </div>
        </div>
      `).join('');
    }

    window.removeProject = async function(slug) {
      if (!confirm('Remove project "' + slug + '" from work/index.html and index.html?')) return;
      const delCase = confirm('Also delete /work/' + slug + '/ case study directory if it exists?');
      await api('/api/projects/' + encodeURIComponent(slug) + '?delete_case_study=' + delCase, { method: 'DELETE' });
      toast('Deleted project: ' + slug);
      loadProjects();
    };

    document.getElementById('project-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const editingSlug = document.getElementById('p-editing-slug').value;
      const mockupLinesRaw = document.getElementById('p-mockup-lines').value.split('\\n').map(s => s.trim()).filter(Boolean);
      const mockup_lines = mockupLinesRaw.map(line => {
        const idx = line.indexOf(':');
        return idx > -1 ? { tag: line.slice(0, idx).trim(), text: line.slice(idx + 1).trim() } : { tag: 'INFO', text: line };
      });
      const body = {
        title: document.getElementById('p-title').value,
        slug: document.getElementById('p-slug').value || null,
        category: document.getElementById('p-category').value,
        badge_primary: document.getElementById('p-badge1').value,
        badge_primary_style: document.getElementById('p-badge-style').value,
        badge_secondary: document.getElementById('p-badge2').value,
        description: document.getElementById('p-desc').value,
        bullets: document.getElementById('p-bullets').value.split('\\n').map(s => s.trim()).filter(Boolean),
        tech_stack: document.getElementById('p-tech').value.split(',').map(s => s.trim()).filter(Boolean),
        live_url: document.getElementById('p-live').value || null,
        github_url: document.getElementById('p-github').value || null,
        video_url: document.getElementById('p-video').value || null,
        mockup_title: document.getElementById('p-mockup-title').value || null,
        mockup_lines,
        feature_on_home: document.getElementById('p-home').checked,
        create_case_study: document.getElementById('p-case').checked,
      };
      const res = editingSlug
        ? await api('/api/projects/' + encodeURIComponent(editingSlug), { method: 'PUT', body: JSON.stringify(body) })
        : await api('/api/projects', { method: 'POST', body: JSON.stringify(body) });
      toast(res.message);
      resetProjectForm();
      loadProjects();
    });

    // ---------------- EXPERIENCE ----------------
    let expCache = [];
    function resetExpForm() {
      document.getElementById('exp-form').reset();
      document.getElementById('e-editing-idx').value = '';
      document.getElementById('exp-form-heading').textContent = 'Add Experience Entry';
      document.getElementById('e-submit-btn').textContent = 'Add Experience to HTML';
      document.getElementById('e-cancel-btn').style.display = 'none';
    }
    document.getElementById('e-cancel-btn').addEventListener('click', resetExpForm);

    window.editExp = function(idx) {
      const item = expCache.find(x => x.index === idx);
      if (!item) return;
      document.getElementById('e-editing-idx').value = item.index;
      document.getElementById('e-org').value = item.organization;
      document.getElementById('e-role').value = item.role;
      document.getElementById('e-badge').value = item.badge;
      document.getElementById('e-badge-style').value = item.badge_style || 'independent';
      document.getElementById('e-dates').value = item.dates;
      document.getElementById('e-pills').value = (item.meta_pills || []).join(', ');
      document.getElementById('e-ext-label').value = item.external_label || '';
      document.getElementById('e-ext-url').value = item.external_url || '';
      document.getElementById('e-summary').value = item.summary;
      document.getElementById('e-bullets').value = (item.bullets || []).join('\\n');
      document.getElementById('exp-form-heading').textContent = 'Edit Experience: ' + item.organization;
      document.getElementById('e-submit-btn').textContent = 'Save Experience Changes';
      document.getElementById('e-cancel-btn').style.display = 'inline-flex';
      window.scrollTo({ top: 0, behavior: 'smooth' });
    };

    async function loadExperience() {
      const data = await api('/api/experience');
      expCache = data.experience;
      document.getElementById('exp-list').innerHTML = expCache.map(item => `
        <div class="list-item">
          <div class="list-item-head">
            <div>
              <div class="list-item-title">${item.organization}</div>
              <div class="list-item-meta">${item.role} • ${item.dates}</div>
            </div>
            <span class="brand-tag">${item.badge}</span>
          </div>
          <div style="font-size:0.85rem;color:var(--text-muted);">${item.summary}</div>
          <div class="list-item-actions">
            <button class="btn" onclick="editExp(${item.index})">Edit</button>
            <button class="btn btn-danger" onclick="removeExp(${item.index})">Delete</button>
          </div>
        </div>
      `).join('');
    }

    window.removeExp = async function(idx) {
      if (!confirm('Delete this experience entry?')) return;
      const res = await api('/api/experience/' + idx, { method: 'DELETE' });
      toast(res.message);
      loadExperience();
    };

    document.getElementById('exp-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const editIdx = document.getElementById('e-editing-idx').value;
      const body = {
        organization: document.getElementById('e-org').value,
        role: document.getElementById('e-role').value,
        badge: document.getElementById('e-badge').value,
        badge_style: document.getElementById('e-badge-style').value,
        dates: document.getElementById('e-dates').value,
        position: document.getElementById('e-pos').value,
        meta_pills: document.getElementById('e-pills').value.split(',').map(s => s.trim()).filter(Boolean),
        external_label: document.getElementById('e-ext-label').value || null,
        external_url: document.getElementById('e-ext-url').value || null,
        summary: document.getElementById('e-summary').value,
        bullets: document.getElementById('e-bullets').value.split('\\n').map(s => s.trim()).filter(Boolean),
      };
      const res = editIdx !== ''
        ? await api('/api/experience/' + editIdx, { method: 'PUT', body: JSON.stringify(body) })
        : await api('/api/experience', { method: 'POST', body: JSON.stringify(body) });
      toast(res.message);
      resetExpForm();
      loadExperience();
    });

    // ---------------- HERO ----------------
    async function loadHero() {
      const h = await api('/api/hero');
      document.getElementById('h-eyebrow').value = h.eyebrow;
      document.getElementById('h-heading').value = h.heading;
      document.getElementById('h-intro').value = h.intro;
      document.getElementById('h-cta1-lbl').value = h.cta1_label;
      document.getElementById('h-cta1-href').value = h.cta1_href;
      document.getElementById('h-cta2-lbl').value = h.cta2_label;
      document.getElementById('h-cta2-href').value = h.cta2_href;
      document.getElementById('h-gh').value = h.github_url;
      document.getElementById('h-li').value = h.linkedin_url;
      document.getElementById('h-mfn').value = h.madefornothing_url;
      document.getElementById('h-proj-lbl').value = h.projects_label;
      document.getElementById('h-proj-title').value = h.projects_title;
      document.getElementById('h-proj-desc').value = h.projects_desc;
      document.getElementById('h-call-lbl').value = h.callout_label;
      document.getElementById('h-call-head').value = h.callout_heading;
      document.getElementById('h-call-lead').value = h.callout_lead;
      document.getElementById('h-call-btn-lbl').value = h.callout_btn_label;
      document.getElementById('h-call-btn-href').value = h.callout_btn_href;
      document.getElementById('h-status-container').innerHTML = h.status_items.map((it, i) => `
        <div class="row-2">
          <div class="form-group"><label>Status ${i + 1} Label</label><input type="text" class="h-st-label" value="${it.label.replace(/"/g, '&quot;')}"></div>
          <div class="form-group"><label>Status ${i + 1} Value</label><input type="text" class="h-st-val" value="${it.value.replace(/"/g, '&quot;')}"></div>
        </div>
      `).join('');
    }

    document.getElementById('hero-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const labels = [...document.querySelectorAll('.h-st-label')];
      const vals = [...document.querySelectorAll('.h-st-val')];
      const res = await api('/api/hero', {
        method: 'PUT',
        body: JSON.stringify({
          eyebrow: document.getElementById('h-eyebrow').value,
          heading: document.getElementById('h-heading').value,
          intro: document.getElementById('h-intro').value,
          cta1_label: document.getElementById('h-cta1-lbl').value,
          cta1_href: document.getElementById('h-cta1-href').value,
          cta2_label: document.getElementById('h-cta2-lbl').value,
          cta2_href: document.getElementById('h-cta2-href').value,
          github_url: document.getElementById('h-gh').value,
          linkedin_url: document.getElementById('h-li').value,
          madefornothing_url: document.getElementById('h-mfn').value,
          projects_label: document.getElementById('h-proj-lbl').value,
          projects_title: document.getElementById('h-proj-title').value,
          projects_desc: document.getElementById('h-proj-desc').value,
          callout_label: document.getElementById('h-call-lbl').value,
          callout_heading: document.getElementById('h-call-head').value,
          callout_lead: document.getElementById('h-call-lead').value,
          callout_btn_label: document.getElementById('h-call-btn-lbl').value,
          callout_btn_href: document.getElementById('h-call-btn-href').value,
          status_items: labels.map((el, i) => ({ label: el.value, value: vals[i].value })),
        }),
      });
      toast(res.message);
    });

    // ---------------- ABOUT ----------------
    async function loadAbout() {
      const a = await api('/api/about');
      document.getElementById('a-heading').value = a.heading;
      document.getElementById('a-tech').value = a.tech_stack.join(', ');
      document.getElementById('a-paras-container').innerHTML = a.paragraphs.map((p, i) => `
        <div class="form-group"><label>Paragraph ${i + 1}</label><textarea class="a-para">${p}</textarea></div>
      `).join('');
      document.getElementById('a-facts-container').innerHTML = a.facts.map((f, i) => `
        <div class="row-2">
          <div class="form-group"><label>Quick Fact ${i + 1} Label</label><input type="text" class="a-fact-lbl" value="${f.label.replace(/"/g, '&quot;')}"></div>
          <div class="form-group"><label>Value ${f.href ? '(URL: ' + f.href + ')' : ''}</label><input type="text" class="a-fact-val" data-href="${f.href || ''}" value="${f.value.replace(/"/g, '&quot;')}"></div>
        </div>
      `).join('');
    }

    document.getElementById('about-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const paragraphs = [...document.querySelectorAll('.a-para')].map(el => el.value);
      const lbls = [...document.querySelectorAll('.a-fact-lbl')];
      const vals = [...document.querySelectorAll('.a-fact-val')];
      const facts = lbls.map((el, i) => ({ label: el.value, value: vals[i].value, href: vals[i].dataset.href || null }));
      const res = await api('/api/about', {
        method: 'PUT',
        body: JSON.stringify({
          heading: document.getElementById('a-heading').value,
          paragraphs,
          tech_stack: document.getElementById('a-tech').value.split(',').map(s => s.trim()).filter(Boolean),
          facts,
        }),
      });
      toast(res.message);
    });

    // ---------------- CONTACT & GLOBAL ----------------
    async function loadContactAndGlobal() {
      const [c, g] = await Promise.all([api('/api/contact'), api('/api/global')]);
      document.getElementById('c-email').value = c.email;
      document.getElementById('c-note').value = c.primary_note;
      document.getElementById('c-li-url').value = c.linkedin_url;
      document.getElementById('c-li-handle').value = c.linkedin_handle;
      document.getElementById('c-gh-url').value = c.github_url;
      document.getElementById('c-gh-handle').value = c.github_handle;
      document.getElementById('c-mfn-url').value = c.madefornothing_url;
      document.getElementById('c-mfn-handle').value = c.madefornothing_handle;
      document.getElementById('c-loc').value = c.location_text;
      document.getElementById('c-avail').value = c.availability_text;
      document.getElementById('g-brand').value = g.brand_name;
      document.getElementById('g-footer').value = g.footer_text;
    }

    document.getElementById('contact-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const res = await api('/api/contact', {
        method: 'PUT',
        body: JSON.stringify({
          email: document.getElementById('c-email').value,
          primary_note: document.getElementById('c-note').value,
          linkedin_url: document.getElementById('c-li-url').value,
          linkedin_handle: document.getElementById('c-li-handle').value,
          github_url: document.getElementById('c-gh-url').value,
          github_handle: document.getElementById('c-gh-handle').value,
          madefornothing_url: document.getElementById('c-mfn-url').value,
          madefornothing_handle: document.getElementById('c-mfn-handle').value,
          location_text: document.getElementById('c-loc').value,
          availability_text: document.getElementById('c-avail').value,
        }),
      });
      toast(res.message);
    });

    document.getElementById('global-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const res = await api('/api/global', {
        method: 'PUT',
        body: JSON.stringify({
          brand_name: document.getElementById('g-brand').value,
          footer_text: document.getElementById('g-footer').value,
        }),
      });
      toast(res.message);
    });

    // ---------------- PAGES, SEO & RAW HTML ----------------
    let pagesCache = [];
    async function loadPages() {
      const data = await api('/api/pages');
      pagesCache = data.pages;
      const options = pagesCache.map(p => `<option value="${p.path}">${p.path}</option>`).join('');
      document.getElementById('cb-page').innerHTML = options;
      document.getElementById('seo-page').innerHTML = options;
      document.getElementById('raw-page').innerHTML = options;
      syncSeoFields();
    }

    function syncSeoFields() {
      const sel = document.getElementById('seo-page').value;
      const found = pagesCache.find(p => p.path === sel);
      if (!found) return;
      document.getElementById('seo-title').value = found.title;
      document.getElementById('seo-desc').value = found.description;
      document.getElementById('custom-blocks-list').innerHTML = found.custom_blocks.map(b => `
        <div class="list-item">
          <div class="list-item-head">
            <div><div class="list-item-title">${b.heading}</div><div class="list-item-meta">${found.path} • ID: ${b.id}</div></div>
            <button class="btn btn-danger" onclick="removeBlock('${found.path}', '${b.id}')">Remove</button>
          </div>
        </div>
      `).join('');
    }
    document.getElementById('seo-page').addEventListener('change', syncSeoFields);

    window.removeBlock = async function(pagePath, blockId) {
      await api('/api/custom-block?page_path=' + encodeURIComponent(pagePath) + '&block_id=' + encodeURIComponent(blockId), { method: 'DELETE' });
      toast('Removed custom section.');
      loadPages();
    };

    document.getElementById('custom-block-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const res = await api('/api/custom-block', {
        method: 'POST',
        body: JSON.stringify({
          page_path: document.getElementById('cb-page').value,
          label: document.getElementById('cb-label').value,
          heading: document.getElementById('cb-heading').value,
          body_html: document.getElementById('cb-body').value,
        }),
      });
      toast(res.message);
      e.target.reset();
      loadPages();
    });

    document.getElementById('seo-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const res = await api('/api/pages/seo', {
        method: 'PUT',
        body: JSON.stringify({
          page_path: document.getElementById('seo-page').value,
          title: document.getElementById('seo-title').value,
          description: document.getElementById('seo-desc').value,
        }),
      });
      toast(res.message);
      loadPages();
    });

    document.getElementById('raw-load-btn').addEventListener('click', async () => {
      const p = document.getElementById('raw-page').value;
      const data = await api('/api/pages/raw?page_path=' + encodeURIComponent(p));
      document.getElementById('raw-html-area').value = data.html_content;
      toast('Loaded ' + p);
    });

    document.getElementById('raw-save-btn').addEventListener('click', async () => {
      const p = document.getElementById('raw-page').value;
      const html_content = document.getElementById('raw-html-area').value;
      const res = await api('/api/pages/raw', { method: 'PUT', body: JSON.stringify({ page_path: p, html_content }) });
      toast(res.message);
    });

    Promise.all([loadProjects(), loadExperience(), loadHero(), loadAbout(), loadContactAndGlobal(), loadPages()])
      .catch(err => toast('Error: ' + err.message));
  </script>
</body>
</html>
"""


@app.get("/dashboard", response_class=HTMLResponse)
@app.get("/dashboard/", response_class=HTMLResponse)
def dashboard_page():
    return HTMLResponse(content=DASHBOARD_HTML, headers={"Cache-Control": "no-store"})


# =============================================================================
# Static Portfolio Catch-All Route (Clean Extensionless URLs)
# =============================================================================
@app.get("/{full_path:path}")
@app.get("/", include_in_schema=False)
def serve_portfolio(request: Request, full_path: str = ""):
    clean = full_path.strip("/")

    if clean:
        candidate = (BASE_DIR / clean).resolve()
        if str(candidate).startswith(str(BASE_DIR)) and candidate.is_file():
            media_type, _ = mimetypes.guess_type(str(candidate))
            headers = {"Cache-Control": "no-store"} if candidate.suffix == ".html" else {}
            return FileResponse(candidate, media_type=media_type, headers=headers)

        index_candidate = (BASE_DIR / clean / "index.html").resolve()
        if str(index_candidate).startswith(str(BASE_DIR)) and index_candidate.is_file():
            return FileResponse(index_candidate, media_type="text/html", headers={"Cache-Control": "no-store"})
    else:
        root_index = BASE_DIR / "index.html"
        if root_index.is_file():
            return FileResponse(root_index, media_type="text/html", headers={"Cache-Control": "no-store"})

    not_found = BASE_DIR / "404.html"
    if not_found.is_file():
        return HTMLResponse(content=not_found.read_text(encoding="utf-8"), status_code=404)
    return JSONResponse({"detail": "Not Found"}, status_code=404)


if __name__ == "__main__":
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
