import os

class Config:
    SECRET_KEY = 'thanh_bao_kiem_secret'
    SQLALCHEMY_DATABASE_URI = 'sqlite:///game_v5.db'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    ADMIN_PASSWORD = 'admin123'
