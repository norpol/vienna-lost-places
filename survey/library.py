"""Record the first search page for each case. The results are discovery aids only."""

import json
from pathlib import Path
from urllib.parse import quote_plus

from .archive import ARTICLES, BeautifulSoup, ThreadPoolExecutor, download

LIB = "https://www.digital.wienbibliothek.at/search/quick?query="


def lookup(query):
    path = download(LIB + quote_plus(query), ARTICLES / (quote_plus(query) + ".htm"), 3)
    soup = BeautifulSoup(path.read_bytes(), "html.parser")
    text = " ".join(soup.stripped_strings)
    path.with_suffix(".results").write_text(text)
    print(query, text[0:55], len(text))


if __name__ == "__main__":
    with ThreadPoolExecutor(3) as pool:
        list(
            pool.map(
                lookup,
                sorted(
                    {
                        r["query"]
                        for r in json.loads(Path("data/places.json").read_text())
                    }
                ),
            )
        )
