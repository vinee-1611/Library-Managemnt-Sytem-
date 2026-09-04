import logging
import hashlib
from datetime import datetime
from flask import current_app
from models import db
from models.newsletter import NewsletterArticle

logger = logging.getLogger(__name__)

AI_TOPICS = [
    'artificial+intelligence', 'generative+ai', 'large+language+models',
    'machine+learning', 'robotics', 'computer+vision', 'ai+research',
    'ai+tools', 'ai+companies', 'ai+education'
]


class NewsletterService:
    def fetch_latest_news(self, limit=30):
        articles = []
        api_key = current_app.config.get('NEWS_API_KEY')
        if api_key:
            try:
                import requests
                for topic in AI_TOPICS[:3]:
                    resp = requests.get(
                        'https://newsapi.org/v2/everything',
                        params={
                            'q': topic,
                            'sortBy': 'publishedAt',
                            'pageSize': 10,
                            'language': 'en',
                            'apiKey': api_key
                        },
                        timeout=20
                    )
                    if resp.status_code == 200:
                        for item in resp.json().get('articles', []):
                            articles.append({
                                'title': item['title'],
                                'summary': item.get('description', ''),
                                'source': item.get('source', {}).get('name', ''),
                                'url': item['url'],
                                'published_date': item.get('publishedAt'),
                                'category': 'AI',
                                'image_url': item.get('urlToImage')
                            })
            except Exception as e:
                logger.error(f'News API fetch failed: {str(e)}')

        if not articles:
            articles = self._fetch_rss_feeds()
        return articles

    def _fetch_rss_feeds(self):
        feeds = [
            ('https://feeds.feedburner.com/TechCrunch/AI', 'AI'),
            ('https://www.technologyreview.com/feed/', 'AI'),
            ('https://feeds.arstechnica.com/arstechnica/technology-lab', 'AI'),
        ]
        articles = []
        try:
            import feedparser
            for url, category in feeds:
                try:
                    parsed = feedparser.parse(url)
                    for entry in parsed.entries[:10]:
                        articles.append({
                            'title': entry.get('title', ''),
                            'summary': entry.get('summary', ''),
                            'source': url.split('/')[2] if '/' in url else 'AI News',
                            'url': entry.get('link', ''),
                            'published_date': entry.get('published', None),
                            'category': category,
                            'image_url': None
                        })
                except Exception as e:
                    logger.error(f'RSS feed error {url}: {str(e)}')
        except ImportError:
            logger.warning('feedparser not installed, no RSS fallback')
        return articles

    def save_articles(self, articles):
        added = 0
        for item in articles:
            if not item.get('url') or not item.get('title'):
                continue
            url_hash = hashlib.sha256(item['url'].encode()).hexdigest()
            if NewsletterArticle.query.filter_by(url=item['url']).first():
                continue
            if NewsletterArticle.query.filter_by(title=item['title']).first():
                continue
            published = None
            if item.get('published_date'):
                try:
                    published = datetime.fromisoformat(
                        item['published_date'].replace('Z', '+00:00')
                    )
                except (ValueError, TypeError):
                    try:
                        published = datetime.strptime(
                            item['published_date'], '%a, %d %b %Y %H:%M:%S %z'
                        )
                    except (ValueError, TypeError):
                        published = None
            article = NewsletterArticle(
                title=item['title'][:500],
                summary=item.get('summary', '')[:2000] or None,
                source=item.get('source'),
                url=item['url'],
                category=item.get('category', 'AI'),
                published_date=published,
                image_url=item.get('image_url')
            )
            db.session.add(article)
            added += 1
        db.session.commit()
        return added

    def update_newsletter(self):
        articles = self.fetch_latest_news()
        added = self.save_articles(articles)
        db.session.expire_all()
        return {'total': len(articles), 'added': added}

    def get_latest(self, limit=6):
        return NewsletterArticle.query.filter_by(is_active=True)\
            .order_by(NewsletterArticle.is_featured.desc(),
                      NewsletterArticle.published_date.desc())\
            .order_by(NewsletterArticle.id.desc())\
            .limit(limit).all()


newsletter_service = NewsletterService()