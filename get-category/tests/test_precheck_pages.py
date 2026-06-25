import unittest

from scripts.precheck_pages import count_article_candidates_in_html


class PrecheckPagesTests(unittest.TestCase):
    def test_counts_article_candidates_without_url_pattern_filtering(self):
        html = """
        <html>
          <body>
            <main>
              <ul class="news-list">
                <li><a href="/a/2026/06/alpha.html">Alpha headline</a></li>
                <li><a href="https://external.example/story?id=42">External headline</a></li>
              </ul>
            </main>
          </body>
        </html>
        """

        self.assertEqual(count_article_candidates_in_html(html), 2)

    def test_ignores_navigation_footer_and_pagination_links(self):
        html = """
        <html>
          <body>
            <nav><a href="/news">News</a></nav>
            <main>
              <a href="/stories/one">Useful headline</a>
              <div class="pager">
                <a href="?page=2">下一页</a>
                <a href="?page=3">3</a>
              </div>
            </main>
            <footer><a href="/contact">Contact</a></footer>
          </body>
        </html>
        """

        self.assertEqual(count_article_candidates_in_html(html), 1)


if __name__ == "__main__":
    unittest.main()
