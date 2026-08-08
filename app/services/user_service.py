from sqlalchemy.orm import Session
from app.models import User


def get_or_create_user(session: Session, telegram_id: str, first_name: str = "", username: str = "") -> User:
    user = session.query(User).filter(User.telegram_id == str(telegram_id)).first()
    if user:
        return user
    user = User(telegram_id=str(telegram_id), first_name=first_name, username=username)
    session.add(user)
    session.flush()
    return user
