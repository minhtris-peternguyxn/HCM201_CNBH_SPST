from extensions import db

class Player(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    sid = db.Column(db.String(100), unique=True, nullable=False)
    name = db.Column(db.String(100), nullable=False)
    i = db.Column(db.Integer, default=50) # Liêm Chính
    e = db.Column(db.Integer, default=50) # Kinh Tế
    t = db.Column(db.Integer, default=50) # Lòng Dân
    h = db.Column(db.Integer, default=0)  # Độ Nóng
    is_banned = db.Column(db.Boolean, default=False)
    turn = db.Column(db.Integer, default=1)
    cards = db.Column(db.String(255), default="Scanner,Denounce,Immunity")
    choice_submitted = db.Column(db.Boolean, default=False) # For Sync Turns
    last_active = db.Column(db.Float, default=0.0) # Timestamp
    token = db.Column(db.String(36), nullable=True) # UUID Token for Auth
    skip_inspection = db.Column(db.Boolean, default=False) # Immunity Active
    score = db.Column(db.Integer, default=0) # Final Additive Score

    def to_dict(self):
        # Clean Name logic (duplicated from app.py get_session_name)
        clean_name = self.name
        if "_" in clean_name:
             parts = clean_name.rsplit('_', 2)
             if len(parts) >= 3 and parts[1] == "S":
                  clean_name = parts[0]
             else:
                  clean_name = clean_name.rsplit('_', 1)[0]

        return {
            "id": self.id,
            "sid": self.sid,
            "name": clean_name, # Return Clean Name
            "full_name": self.name, # Keep track if needed
            "i": self.i,
            "e": self.e,
            "t": self.t,
            "h": self.h,
            "score": self.score,
            "is_banned": self.is_banned,
            "turn": self.turn,
            "choice_submitted": self.choice_submitted,
            "cards": self.cards.split(",") if self.cards else []
        }

class GlobalState(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    is_registration_open = db.Column(db.Boolean, default=False)
    is_game_started = db.Column(db.Boolean, default=False)
    current_turn = db.Column(db.Integer, default=1)
    room_password = db.Column(db.String(50), nullable=True)
    session_id = db.Column(db.String(50), default="INIT")
    max_turns = db.Column(db.Integer, default=15)

