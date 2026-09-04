from datetime import datetime
from models import db


class NewsletterArticle(db.Model):
    __tablename__ = 'newsletter_articles'

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(500), nullable=False)
    summary = db.Column(db.Text)
    source = db.Column(db.String(200))
    url = db.Column(db.String(1000), unique=True, nullable=False)
    category = db.Column(db.String(100))
    published_date = db.Column(db.DateTime)
    fetched_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_featured = db.Column(db.Boolean, default=False)
    is_active = db.Column(db.Boolean, default=True)
    image_url = db.Column(db.String(1000))

    @property
    def display_date(self):
        if self.published_date:
            return self.published_date.strftime('%d %B %Y')
        return self.fetched_at.strftime('%d %B %Y')
