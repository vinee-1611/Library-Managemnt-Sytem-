from flask import Blueprint, render_template, request
from models import db
from models.book import Book
from models.newsletter import NewsletterArticle
from models.system import SystemSetting
from services.newsletter_service import newsletter_service

main_bp = Blueprint('main', __name__)


@main_bp.route('/')
def index():
    query = request.args.get('q', '').strip()
    books = []
    library_name = SystemSetting.get('library_name', 'College Library')
    newsletter = newsletter_service.get_latest(3)

    if query:
        search = f'%{query}%'
        books = Book.query.filter(
            db.or_(
                Book.title.ilike(search),
                Book.author.ilike(search),
                Book.book_code.ilike(search)
            )
        ).limit(10).all()
    else:
        featured = Book.query.order_by(Book.date_added.desc()).limit(6).all()
        books = featured

    return render_template('index.html', query=query, books=books,
                           featured=books,
                           library_name=library_name,
                           newsletter=newsletter)


@main_bp.route('/news')
def news():
    articles = newsletter_service.get_latest(30)
    return render_template('news.html', articles=articles)


@main_bp.route('/about')
def about():
    library_name = SystemSetting.get('library_name', 'College Library')
    return render_template('about.html', library_name=library_name)