"""Download public history entries into the private research cache."""

import sys
from urllib.parse import quote

from bs4 import BeautifulSoup

from .sources import WORK, ThreadPoolExecutor, download

ARTICLES = WORK / "research"
ARTICLES.mkdir(exist_ok=True)
WIKI = "https://www.geschichtewiki.wien.gv.at/"


def consult(slug):
    url = WIKI + quote(slug, safe="()_")
    try:
        f = download(url, ARTICLES / (slug.replace("/", "_") + ".html"), 2)
        doc = BeautifulSoup(f.read_bytes(), "html.parser")
        content = (
            doc.select_one(".mw-parser-output") or doc.select_one("#content") or doc
        )
        article = "\n".join(
            " ".join(t.stripped_strings) for t in content.select("h2,h3,p,li")
        )
        f.with_suffix(".txt").write_text(article)
        print(slug, len(article), article[:130], flush=True)
    except Exception as e:
        print(slug, e, flush=True)


if __name__ == "__main__":
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(consult, sys.argv[1:]))
