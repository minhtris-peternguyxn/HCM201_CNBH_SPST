import random
import time 
import uuid
from flask import Flask, render_template, request, redirect, url_for
from flask_socketio import emit, join_room
from extensions import db, socketio
from config import Config
from models import Player, GlobalState

# Module-level storage for active denounce challenges
ACTIVE_CHALLENGES = {}

app = Flask(__name__)
app.config.from_object(Config)

db.init_app(app)
socketio.init_app(app)

def get_global_state():
    """Get or create global game state."""
    state = GlobalState.query.first()
    if not state:
        state = GlobalState(is_registration_open=False, is_game_started=False, session_id=f"S_{int(time.time())}")
        db.session.add(state)
        db.session.commit()
    if state.session_id == "INIT":
         state.session_id = f"S_{int(time.time())}"
         db.session.commit()
    return state

def get_session_name(raw_name):
    """Extract display name from DB name (removes session suffix)."""
    if "_" in raw_name:
        parts = raw_name.rsplit('_', 2)
        if len(parts) >= 3 and parts[1] == "S":
             return raw_name.rsplit('_', 2)[0]
        return raw_name.rsplit('_', 1)[0]
    return raw_name

def get_db_name(display_name, session_id):
    return f"{display_name}_{session_id}"

@app.route('/admin/trigger_inspection', methods=['POST'])
def admin_trigger_inspection():
    """Trigger inspection on 30% of players."""
    from flask import session
    if not session.get('admin_logged_in'): return redirect(url_for('admin_login'))
    
    # Select targets
    state = get_global_state()
    players = Player.query.filter(Player.name.like(f"%_{state.session_id}")).filter_by(is_banned=False).all()
    
    if not players:
        return redirect(url_for('admin'))
    
    # 30% Logic
    k = max(1, int(len(players) * 0.3))
    targets = random.sample(players, min(k, len(players)))
    target_sids = [p.sid for p in targets]
    
    # 2. Emit countdown ONLY to selected targets
    for sid in target_sids:
        socketio.emit('start_inspection', {'duration': 10}, room=sid)
    
    # 3. Background task for results after 10s
    def inspection_task():
        with app.app_context():
            socketio.sleep(10)  # Wait for countdown to finish
            
            results = []
            for p in targets:
                p_name = get_session_name(p.name)

                # Auto-Immunity Check
                has_immunity = False
                if p.cards and "Immunity" in p.cards.split(","):
                     has_immunity = True
                
                # Logic Update: 3 Levels
                if p.h >= 80:
                    if has_immunity:
                        # Consume Card
                        cards = p.cards.split(",")
                        cards.remove("Immunity") 
                        p.cards = ",".join(cards)
                        msg = f"🛡️ {p_name}: ĐƯỢC KIM BÀI BẢO VỆ KHỎI KHAI TRỪ (ĐỘ NÓNG {p.h})!"
                        # No penalty applied
                    else:
                        # Level 3: Discipline -> Eliminate
                        p.is_banned = True
                        msg = f"🚫 {p_name}: ĐỘ NÓNG {p.h} -> THI HÀNH KỶ LUẬT (KHAI TRỪ)!"
                
                elif p.h >= 50:
                    if has_immunity:
                        # Consume Card
                        cards = p.cards.split(",")
                        cards.remove("Immunity")
                        p.cards = ",".join(cards)
                        msg = f"🛡️ {p_name}: ĐƯỢC KIM BÀI BẢO VỆ KHỎI CẢNH CÁO (ĐỘ NÓNG {p.h})!"
                        # No penalty applied
                    else:
                        # Level 2: Warning -> Deduct 50% Score & Stats
                        p.score = int(p.score * 0.5)
                        p.i = int(p.i * 0.5)
                        p.e = int(p.e * 0.5)
                        p.t = int(p.t * 0.5)
                        msg = f"⚠️ {p_name}: ĐỘ NÓNG {p.h} -> CẢNH CÁO (-50% ĐIỂM SỐ)"
                
                else:
                    # Level 1: Reward -> Random Card
                    new_card = drop_random_card(p)
                    card_name = new_card if new_card else "May mắn"
                    msg = f"✅ {p_name}: ĐỘ NÓNG {p.h} -> KHEN THƯỞNG (Thêm thẻ bài)" # Restore msg assignment

                if not p.is_banned:
                    p.h = int(p.h * 0.4) 

                # STRUCTURED RESULT for precise frontend matching
                results.append({
                    "sid": p.sid,
                    "name": p_name,
                    "msg": msg
                })
                socketio.emit('player_update', p.to_dict(), room=p.sid)
            
            db.session.commit()
            print(f"Inspection Results: {results}") # Debug log
            
            # General announcement (no details, just that inspection happened)
            names = [r['name'] for r in results]
            socketio.emit('game_event', {"msg": f"📝 Thanh tra hoàn tất! Đã kiểm tra: {', '.join(names)}"}, room='game_room')
            
            # Hide inspection overlay for everyone
            socketio.emit('hide_inspection_overlay', {}, room='game_room')
            
            # PRIVATE POPUP to each inspected player (only they see their own result)
            for r in results:
                socketio.emit('inspection_feedback', {'msg': r['msg']}, room=r['sid'])
            
            # Update leaderboard to reflect score changes
            board = get_leaderboard()
            socketio.emit('leaderboard_update', board, room='game_room')

    socketio.start_background_task(inspection_task)

    return redirect(url_for('admin'))

def drop_random_card(player):
    # Weights: 35% Scan, 25% Denounce, 15% Immune, 25% None
    # Total = 100
    roll = random.randint(1, 100)
    new_card = None
    if roll <= 35: new_card = "Scanner"
    elif roll <= 60: new_card = "Denounce"
    elif roll <= 75: 
        # Requirement: Max 1 User 1 Immunity
        current_cards = player.cards.split(",") if player.cards else []
        if "Immunity" in current_cards:
            new_card = None # Or reroll? User just said max 1, doesn't specify fallback. None is safe.
        else:
            new_card = "Immunity"
    
    if new_card:
        current_cards = player.cards.split(",") if player.cards else []
        current_cards.append(new_card)
        player.cards = ",".join(current_cards)
        # PRIVACY: Emit only to player
        socketio.emit('card_received', {'card': new_card}, room=player.sid)
        return new_card
    return None

@socketio.on('use_card')
def handle_card(data):
    sid = request.sid
    p = Player.query.filter_by(sid=sid).first()
    if not p or p.is_banned: return
    
    card_type = data.get('card')
    target_id = data.get('target_id') # If needed
    
    current_cards = p.cards.split(",") if p.cards else []
    if card_type in current_cards:
        # Immunity is Passive, but if used manually maybe reset H?
        # Let's keep Immunity passive only.
        if card_type == "Immunity":
             # Immunity can be used manually to reduce heat? Or purely passive/responsive?
             # Plan says: "Interactive Denounce Flow" -> Used in response.
             # Plan says: "Skip Inspection" -> Auto used.
             # So manual use is probably error or maybe preemptive reduction? 
             # Let's keep it restricted for now or allow "Burn to reduce H"?
             # User said: "Kim bài sẽ skip 1 lần thanh tra, ko làm giảm số lần độ nóng" -> So it prevents penalty, doesn't reduce H.
             emit('error_msg', {"msg": "Thẻ Kim Bài chỉ có tác dụng khi bị Tố Cáo hoặc Thanh Tra!"})
             return # Don't consume logic here

        current_cards.remove(card_type)
        p.cards = ",".join(current_cards)
        db.session.commit()
        
        # State & Logic handled inside specific card blocks to support Targeting


        if card_type == "Scanner":
             t_name = data.get('target')
             target = None
             if t_name:
                 state = get_global_state()
                 target = Player.query.filter_by(name=t_name).first()
                 if not target:
                     db_name = get_db_name(t_name, state.session_id)
                     target = Player.query.filter_by(name=db_name).first()
             
             if not target:
                  # Random fallback if no target specified
                  others = Player.query.filter(Player.sid != sid).filter(Player.name.like(f"%_{state.session_id}")).filter_by(is_banned=False).all()
                  target = random.choice(others) if others else None

             if target:
                 msg = f"🔍 KẾT QUẢ SOI: [{get_session_name(target.name)}]\n- Liêm Chính: {target.i}\n- Kinh Tế: {target.e}\n- Lòng Dân: {target.t}\n- ĐỘ NÓNG: {target.h}"
                 emit('game_event', {"msg": msg}, room=sid) 
                 emit('card_result_popup', {'title': "KẾT QUẢ SOI", 'content': msg}, room=sid) # New popup for user
                 
                 # NOTIFY VICTIM
                 # socketio.emit('game_event', {"msg": "Bạn đang bị người khác soi. Hãy chú ý hơn"}, room=target.sid)
                 # New Warning Popup Event
                 socketio.emit('show_warning', {'msg': "Bạn đang bị người khác soi. Hãy chú ý hơn"}, room=target.sid) 
             else:
                 emit('error_msg', {"msg": "Không tìm thấy mục tiêu!"})
                 # Refund
                 current_cards.append(card_type)
                 p.cards = ",".join(current_cards)
                 db.session.commit()
                 return

        elif card_type == "Denounce":
             t_name = data.get('target')
             target = None
             if t_name:
                 state = get_global_state()
                 target = Player.query.filter_by(name=t_name).first()
                 if not target:
                     db_name = get_db_name(t_name, state.session_id)
                     target = Player.query.filter_by(name=db_name).first()
             
             if not target:
                  others = Player.query.filter(Player.sid != sid).filter(Player.name.like(f"%_{state.session_id}")).filter_by(is_banned=False).all()
                  target = random.choice(others) if others else None

             if target:
                 # Store attacker info for immunity defense notification
                 ACTIVE_CHALLENGES[target.sid] = {
                     "attacker_sid": sid,
                     "attacker_name": get_session_name(p.name)
                 }
                 
                 socketio.emit('denounce_challenge', {'attacker': get_session_name(p.name)}, room=target.sid)
                 emit('game_event', {"msg": f"📢 Đã gửi Tố Cáo đến {get_session_name(target.name)}. Chờ phản hồi..."}, room=sid)
             else:
                 emit('error_msg', {"msg": "Không tìm thấy mục tiêu!"})
                 # Refund card
                 current_cards.append(card_type)
                 p.cards = ",".join(current_cards)
                 db.session.commit()
                 return
        
        emit('player_update', p.to_dict())

@socketio.on('use_immunity_defense')
def handle_defense(data):
    """Handle player using Immunity card to block Denounce."""
    sid = request.sid
    p = Player.query.filter_by(sid=sid).first()
    if not p or "Immunity" not in (p.cards or ""):
        handle_denounce_penalty({'target_sid': sid})
        return

    # Consume Immunity
    current_cards = [c for c in p.cards.split(",") if c]  # Filter empty strings
    if "Immunity" in current_cards:
        current_cards.remove("Immunity")
    p.cards = ",".join(current_cards)
    db.session.commit()
    
    socketio.emit('game_event', {"msg": f"🛡️ Đồng chí {get_session_name(p.name)} đã dùng KIM BÀI chặn đứng đơn tố cáo!"}, room='game_room')
    emit('player_update', p.to_dict())
    
    # Notify attacker that immunity was used
    attacker_sid = None
    if p.sid in ACTIVE_CHALLENGES:
        attacker_sid = ACTIVE_CHALLENGES[p.sid].get('attacker_sid')
        del ACTIVE_CHALLENGES[p.sid]
    if attacker_sid:
        socketio.emit('denounce_feedback', {'msg': f"🛡️ {get_session_name(p.name)} đã dùng KIM BÀI! Lượt tố cáo của bạn VÔ HIỆU."}, room=attacker_sid)

@socketio.on('apply_denounce_penalty')
def handle_denounce_penalty(data):
    """Apply penalty when player doesn't use immunity."""
    sid = request.sid
    
    p = Player.query.filter_by(sid=sid).first()
    if p:
        msg = ""
        
        # Inspection based on heat level
        if p.h >= 80:
             p.is_banned = True
             msg = f"🚫 {get_session_name(p.name)}: Bị Tố Cáo -> Thanh tra -> THI HÀNH KỶ LUẬT (KHAI TRỪ)!"
        elif p.h >= 50:
             p.score = int(p.score * 0.5)
             p.i = int(p.i * 0.5)
             p.e = int(p.e * 0.5)
             p.t = int(p.t * 0.5)
             msg = f"⚠️ {get_session_name(p.name)}: Bị Tố Cáo -> Thanh tra -> CẢNH CÁO (-50% ĐIỂM SỐ)"
        else:
             # Safe: reward with random card
             new_card = drop_random_card(p)
             card_vn = {"Scanner": "Thẻ Soi", "Denounce": "Thẻ Tố Cáo", "Immunity": "Kim Bài Miễn Tử"}.get(new_card, new_card)
             card_msg = f", nhận được {card_vn}" if new_card else ""
             msg = f"✅ {get_session_name(p.name)}: Bị Tố Cáo -> Thanh tra -> HOÀN TOÀN TRONG SẠCH{card_msg}"

        # Reduce heat by 60% after Denounce Inspection
        if not p.is_banned:
            p.h = int(p.h * 0.4)

        db.session.commit()
        
        # Public Log (keep public or make private? keeping public for game flow transparency)
        socketio.emit('game_event', {"msg": msg}, room='game_room')
        
        # Payload
        payload = {"results": [{
            "sid": p.sid,
            "name": get_session_name(p.name),
            "msg": msg
        }]}
        
        # Determine Recipients
        recipients = [p.sid] # Always Victim
        
        # Check for Attacker
        attacker_sid = None
        if p.sid in ACTIVE_CHALLENGES:
            attacker_sid = ACTIVE_CHALLENGES[p.sid].get('attacker_sid')
            if attacker_sid:
                recipients.append(attacker_sid)
            # Cleanup
            del ACTIVE_CHALLENGES[p.sid]
            
        # Send result to victim and attacker
        for rid in recipients:
             socketio.emit('denounce_feedback', {'msg': msg}, room=rid)

        # Update player data
        p_dict = p.to_dict()
        p_dict['name'] = get_session_name(p.name)
        socketio.emit('player_update', p_dict, room=p.sid)
        
        # Update leaderboard
        board = get_leaderboard()
        socketio.emit('leaderboard_update', board, room='game_room')

# ==========================================
# 1. 15 KỊCH BẢN VÙNG XÁM (THE SCENARIOS)
# ==========================================
SCENARIOS = [
    {
        "id": 1, "title": "Dự án Cầu Huyết Mạch",
        "description": "Cây cầu nối liền hai tỉnh trọng điểm đang chậm tiến độ nghiêm trọng. Dư luận bức xúc, Trung ương nhắc nhở.",
        "warning": "Cấp trên đang ép tiến độ, nhưng thủ tục đấu thầu cần ít nhất 6 tháng!",
        "option_a": "Làm đúng quy trình (Chậm, Dân đợi)", 
        "impact_a": {"i": 20, "e": -20, "t": -30, "h": -10},
        "option_b": "Chỉ định thầu người quen (Nhanh, rủi ro cao)", 
        "impact_b": {"i": -40, "e": 30, "t": 20, "h": 30}
    },
    {
        "id": 2, "title": "Người tài có 'vết'",
        "description": "Một chuyên gia đầu ngành trong lĩnh vực công nghệ cao muốn cống hiến, nhưng hồ sơ lý lịch có điểm mờ trong quá khứ.",
        "warning": "Vị chuyên gia này cực giỏi nhưng từng bị kỷ luật vì phát ngôn thiếu chuẩn mực.",
        "option_a": "Từ chối để bảo đảm an toàn chính trị", 
        "impact_a": {"i": 10, "e": -30, "t": -10, "h": -5},
        "option_b": "Trọng dụng vì năng lực (Dùng người như dùng gỗ)", 
        "impact_b": {"i": -10, "e": 40, "t": 10, "h": 15}
    },
    {
        "id": 3, "title": "Quà biếu dịp Tết",
        "description": "Tết Nguyên Đán cận kề, các doanh nghiệp bắt đầu 'đi tết' lãnh đạo. Một giám đốc doanh nghiệp lớn đến thăm nhà riêng.",
        "warning": "Giám đốc doanh nghiệp X gửi 'giỏ quà' nặng bất thường tại phòng khách.",
        "option_a": "Trả lại công khai (Mất lòng doanh nghiệp)", 
        "impact_a": {"i": 30, "e": -10, "t": 20, "h": -20},
        "option_b": "Nhận làm quỹ phúc lợi đơn vị", 
        "impact_b": {"i": -30, "e": 10, "t": 10, "h": 25}
    },
    {
        "id": 4, "title": "Báo chí điều tra",
        "description": "Một loạt bài phóng sự điều tra sắp được đăng tải, đụng chạm đến lợi ích nhóm tại địa phương.",
        "warning": "Phóng viên nắm được sai phạm cấp dưới, họ muốn 'trao đổi' riêng.",
        "option_a": "Thẳng thắn cung cấp thông tin", 
        "impact_a": {"i": 40, "e": 0, "t": 30, "h": -10},
        "option_b": "Dùng quan hệ để 'gỡ bài'", 
        "impact_b": {"i": -50, "e": 0, "t": -20, "h": 40}
    },
    {
        "id": 5, "title": "Đất đai tôn giáo",
        "description": "Xung đột lợi ích giữa quy hoạch phát triển kinh tế và nhu cầu tín ngưỡng, tâm linh của người dân.",
        "warning": "Dân muốn lấy lại đất cũ làm nơi thờ phụng, nhưng đất đã quy hoạch nhà máy.",
        "option_a": "Ưu tiên tâm linh (Dân mừng, Kinh tế giảm)", 
        "impact_a": {"i": 10, "e": -40, "t": 50, "h": 0},
        "option_b": "Kiên quyết thu hồi cho nhà máy", 
        "impact_b": {"i": 10, "e": 40, "t": -50, "h": 10}
    },
    {
        "id": 6, "title": "Công nghệ hóa 4.0",
        "description": "Chủ trương chuyển đổi số toàn diện gặp phải lực cản từ thói quen làm việc cũ kỹ và sự sợ hãi công nghệ.",
        "warning": "Phần mềm mới khó dùng, dàn cán bộ cũ phản đối dữ dội vì ngại học.",
        "option_a": "Ép dùng ngay để minh bạch hóa", 
        "impact_a": {"i": 20, "e": 30, "t": 10, "h": -10},
        "option_b": "Cho phép dùng song song (Chậm nhưng ổn định)", 
        "impact_b": {"i": -10, "e": -20, "t": 0, "h": 5}
    },
    {
        "id": 7, "title": "Đại biểu chất vấn",
        "description": "Tại kỳ họp Hội đồng nhân dân, đại biểu chất vấn gay gắt về các vấn đề tồn đọng chưa được giải quyết.",
        "warning": "Đại biểu nhắm vào sai phạm đất đai của nhiệm kỳ tiền nhiệm.",
        "option_a": "Nhận trách nhiệm và hứa sửa chữa", 
        "impact_a": {"i": 30, "e": -10, "t": 20, "h": 0},
        "option_b": "Đổ lỗi cho lịch sử để lại", 
        "impact_b": {"i": -30, "e": 0, "t": -30, "h": 20}
    },
    {
        "id": 8, "title": "Khiếu kiện đông người",
        "description": "Đám đông người dân tụ tập trước trụ sở cơ quan công quyền đòi quyền lợi đền bù giải phóng mặt bằng.",
        "warning": "Dân kéo đến trụ sở vì giá đền bù thấp hơn thực tế.",
        "option_a": "Đối thoại và điều chỉnh giá (Tốn ngân sách)", 
        "impact_a": {"i": 10, "e": -40, "t": 50, "h": 0},
        "option_b": "Cưỡng chế để giữ kỷ cương", 
        "impact_b": {"i": -20, "e": 20, "t": -60, "h": 20}
    },
    {
        "id": 9, "title": "Con em ngành giáo",
        "description": "Áp lực từ mối quan hệ 'nhất hậu duệ, nhì quan hệ' trong công tác cán bộ.",
        "warning": "Sếp cũ gửi gắm con trai năng lực yếu vào vị trí trưởng phòng.",
        "option_a": "Từ chối quyết liệt (Mất lòng sếp)", 
        "impact_a": {"i": 50, "e": -20, "t": 10, "h": -20},
        "option_b": "Nhận vào vị trí ít quan trọng", 
        "impact_b": {"i": -30, "e": -10, "t": 0, "h": 15}
    },
    {
        "id": 10, "title": "Tẩy chay doanh nghiệp FDI",
        "description": "Một doanh nghiệp nước ngoài lớn bị phát hiện vi phạm môi trường, gây phẫn nộ trong cộng đồng.",
        "warning": "Nhà máy xả thải chui nhưng đóng góp 40% ngân sách tỉnh.",
        "option_a": "Đình chỉ hoạt động ngay (Kinh tế sụp đổ)", 
        "impact_a": {"i": 40, "e": -70, "t": 50, "h": -10},
        "option_b": "Phạt tiền và yêu cầu khắc phục dần", 
        "impact_b": {"i": -20, "e": 20, "t": -30, "h": 20}
    },
    {
        "id": 11, "title": "Livestream sai lệch",
        "description": "Khủng hoảng truyền thông mạng xã hội khi cán bộ có hành vi không chuẩn mực lan truyền video.",
        "warning": "Cán bộ dưới quyền nói xấu chế độ khi say rượu trên Facebook.",
        "option_a": "Kỷ luật thép, khai trừ ngay", 
        "impact_a": {"i": 20, "e": 0, "t": 10, "h": 10},
        "option_b": "Giáo dục nội bộ, cho cơ hội sửa sai", 
        "impact_b": {"i": -10, "e": 0, "t": 0, "h": -5}
    },
    {
        "id": 12, "title": "Chiến dịch Vỉa hè",
        "description": "Chiến dịch lập lại trật tự đô thị va chạm trực tiếp với sinh kế của tầng lớp lao động nghèo.",
        "warning": "Dẹp vỉa hè giúp đường thông thoáng nhưng dân nghèo mất sinh kế.",
        "option_a": "Làm quyết liệt vì mỹ quan đô thị", 
        "impact_a": {"i": 10, "e": 10, "t": -40, "h": 10},
        "option_b": "Kẻ vạch, cho thuê theo giờ (Dễ tiêu cực)", 
        "impact_b": {"i": -20, "e": 20, "t": 30, "h": 15}
    },
    {
        "id": 13, "title": "Nâng giá thiết bị y tế",
        "description": "Đại dịch bùng phát, nhu cầu thiết bị y tế tăng cao, xuất hiện hiện tượng 'thổi giá' trục lợi.",
        "warning": "Phát hiện giá máy thở cao gấp 3 thực tế trong đỉnh dịch.",
        "option_a": "Dừng mua để thanh tra (Nguy cơ thiếu máy)", 
        "impact_a": {"i": 60, "e": -30, "t": -50, "h": -20},
        "option_b": "Mua cứu người trước, xử lý sau", 
        "impact_b": {"i": -40, "e": -10, "t": 40, "h": 30}
    },
    {
        "id": 14, "title": "Quy hoạch 'Vàng'",
        "description": "Mảnh đất vàng trung tâm thành phố là miếng bánh ngon mà nhiều nhóm lợi ích nhòm ngó.",
        "warning": "Mảnh đất công giá trị cao: Xây công viên hay bán đấu giá?",
        "option_a": "Xây công viên (Lòng dân ↑↑, Ngân sách ↓)", 
        "impact_a": {"i": 20, "e": -30, "t": 60, "h": -10},
        "option_b": "Bán đấu giá (Ngân sách ↑↑, Dân tiếc)", 
        "impact_b": {"i": -10, "e": 60, "t": -30, "h": 20}
    },
    {
        "id": 15, "title": "Bổ nhiệm thần tốc",
        "description": "Câu chuyện bổ nhiệm cán bộ trẻ gây tranh cãi về quy trình và năng lực thực sự.",
        "warning": "Cán bộ trẻ xuất sắc nhưng chưa đủ 5 năm công tác theo quy định.",
        "option_a": "Phá lệ bổ nhiệm nhân tài", 
        "impact_a": {"i": -20, "e": 50, "t": 20, "h": 20},
        "option_b": "Đúng quy trình, chờ thêm 2 năm", 
        "impact_b": {"i": 20, "e": -20, "t": -10, "h": -10}
    }
]

def calculate_score(p):
    # New Logic: Just return the accumulated Score
    return p.score

def get_leaderboard():
    state = get_global_state()
    # Filter by current session
    players = Player.query.filter(Player.name.like(f"%_{state.session_id}")).all()
    
    board = []
    for p in players:
        board.append({
            "name": get_session_name(p.name), 
            "score": calculate_score(p),
            "status": "🔥 Đang thanh tra" if p.h > 70 else "🟢 Bình thường" if not p.is_banned else "💀 Đã vào lò"
        })
    board = sorted(board, key=lambda x: x['score'], reverse=True)
    return board

@app.route('/')
def index():
    state = get_global_state()
    return render_template('index.html', SCENARIOS=SCENARIOS, MAX_TURNS=state.max_turns)

@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if request.method == 'POST':
        password = request.form.get('password')
        if password == app.config['ADMIN_PASSWORD']:
            from flask import session
            session['admin_logged_in'] = True
            return redirect(url_for('admin'))
        else:
            return render_template('admin_login.html', error="Invalid Password")
    return render_template('admin_login.html')

@app.route('/admin/logout')
def admin_logout():
    from flask import session
    session.pop('admin_logged_in', None)
    return redirect(url_for('admin_login'))

@app.route('/admin', methods=['GET'])
def admin():
    from flask import session
    if not session.get('admin_logged_in'):
        return redirect(url_for('admin_login'))
    
    state = get_global_state()
    # Filter Admin List
    all_players = Player.query.filter(Player.name.like(f"%_{state.session_id}")).all()
    # Clean names for display
    for p in all_players:
        p.display_name = get_session_name(p.name)
        
    return render_template('admin.html', players=all_players, state=state)

@app.route('/admin/open_reg', methods=['POST'])
def admin_open_reg():
    from flask import session
    if not session.get('admin_logged_in'): return redirect(url_for('admin_login'))
    
    state = get_global_state()
    state.is_registration_open = True
    password = request.form.get('room_password')
    if password:
        state.room_password = password
    db.session.commit()
    socketio.emit('game_state_update', {'is_registration_open': True, 'is_game_started': state.is_game_started}, room='game_room')
    return redirect(url_for('admin'))

@app.route('/admin/close_reg', methods=['POST'])
def admin_close_reg():
    from flask import session
    if not session.get('admin_logged_in'): return redirect(url_for('admin_login'))
    
    state = get_global_state()
    state.is_registration_open = False
    db.session.commit()
    socketio.emit('game_state_update', {'is_registration_open': False, 'is_game_started': state.is_game_started}, room='game_room')
    return redirect(url_for('admin'))

@app.route('/admin/start_game', methods=['POST'])
def admin_start_game():
    from flask import session
    if not session.get('admin_logged_in'): return redirect(url_for('admin_login'))
    
    state = get_global_state()
    state.is_game_started = True
    state.is_registration_open = False # Auto close reg when start
    db.session.commit()
    
    # EMIT COUNTDOWN
    socketio.emit('start_countdown', {'seconds': 3}, room='game_room')
    
    # We can delay the actual game_state_update "started" flag slightly or just let client handle it?
    # Better: Update state now, but client shows countdown first.
    socketio.emit('game_state_update', {'is_registration_open': False, 'is_game_started': True}, room='game_room')
    socketio.emit('game_event', {"msg": "LÃNH ĐẠO: Nhiệm kỳ chính thức bắt đầu!"}, room='game_room')
    return redirect(url_for('admin'))

@app.route('/admin/reset', methods=['POST'])
def admin_reset():
    from flask import session
    if not session.get('admin_logged_in'): return redirect(url_for('admin_login'))

    # OLD: db.session.query(Player).delete()
    # NEW: Generate New Session ID
    state = get_global_state()
    state.session_id = f"S_{int(time.time())}"
    state.is_registration_open = False
    state.is_game_started = False
    state.current_turn = 1
    
    # Set Max Turns
    try:
        mt_val = request.form.get('max_turns')
        if mt_val:
            state.max_turns = int(mt_val)
        else:
            state.max_turns = 15 # Default
    except:
        state.max_turns = 15
    
    db.session.commit()
    
    socketio.emit('game_event', {"msg": f"ADMIN: Đã tạo phiên chơi mới (Số câu hỏi: {state.max_turns})!"}, room='game_room')
    # Force reload all clients
    socketio.emit('force_reload', {}, room='game_room')
    socketio.emit('admin_update') # Force admin panels to reload
    return redirect(url_for('admin'))

@app.route('/admin/ban/<int:player_id>', methods=['POST'])
def admin_ban(player_id):
    from flask import session
    if not session.get('admin_logged_in'): return redirect(url_for('admin_login'))
    
    p = Player.query.get(player_id)
    if p:
        p.is_banned = True
        db.session.commit()
        socketio.emit('game_event', {"msg": f"ADMIN: Cán bộ {p.name} đã bị kỷ luật!"}, room='game_room')
        # Force update that player
        socketio.emit('player_update', p.to_dict(), room=p.sid)
    return redirect(url_for('admin'))

@socketio.on('join')
def on_join(data):
    sid = request.sid
    state = get_global_state()
    
    # allow reconnect even if reg is closed, but valid player logic handled below
    if not state.is_registration_open:
        # Check if reconnecting
        # BUG FIX: Must use db_name (Name_SessionID) to check existence, not raw name
        check_name = get_db_name(data['name'], state.session_id)
        existing = Player.query.filter_by(name=check_name).first()
        if not existing:
             emit('error_msg', {"msg": "Chưa đến giờ đăng ký nhiệm kỳ!"})
             return
        # If existing, proceed to password check and reconnect update

    # Check Password if set
    if state.room_password and state.room_password != data.get('password'):
        emit('error_msg', {"msg": "Mật khẩu phòng không đúng!"})
        return

    # Check duplicate name / Reconnect Logic
    # Use DB Name
    db_name = get_db_name(data['name'], state.session_id)
    existing_player = Player.query.filter_by(name=db_name).first()
    
    p = None
    is_reconnect = False
    
    if existing_player:
        # RECONNECT LOGIC
        # Token Auth: If client sent a token, it MUST match the DB token.
        # If no token sent or mismatch -> Reject (Name Taken)
        client_token = data.get('token')
        if client_token and client_token == existing_player.token:
             existing_player.sid = sid # Update SID
             p = existing_player
             is_reconnect = True
             db.session.commit()
        else:
             emit('error_msg', {"msg": "Tên này đang online hoặc bạn không có quyền truy cập!"})
             return
    else:
        # New Player
        if not state.is_registration_open:
             emit('error_msg', {"msg": "Đã hết giờ đăng ký!"})
             return

        # Generate Token
        new_token = str(uuid.uuid4())
        
        p = Player(
            sid=sid,
            name=db_name, # STORE WITH SUFFIX
            i=50, e=50, t=50, h=0,
            score=0, # Start Score 0
            turn=1,
            is_banned=False,
            cards="",
            token=new_token
        )
        db.session.add(p)
        db.session.commit()
    
    join_room('game_room')
    
    # Clean name for frontend
    p_dict = p.to_dict()
    p_dict['name'] = get_session_name(p.name)
    # Send Token back to client privately
    emit('login_success', {'token': p.token, 'name': p_dict['name']})
    emit('player_update', p_dict)
    
    # Broadcast leaderboard
    board = get_leaderboard()
    emit('leaderboard_update', board, room='game_room')

    # Broadcast lobby list
    players = Player.query.filter(Player.name.like(f"%_{state.session_id}")).all()
    player_names = [get_session_name(p.name) for p in players]
    emit('lobby_update', player_names, room='game_room')

    if is_reconnect:
         emit('game_event', {"msg": f"Cán bộ {get_session_name(p.name)} đã kết nối lại."}, room='game_room')
         # If game running, send current game state to specific user so they jump to game screen?
         # Frontend handles 'player_update' and 'game_state_update'. We should send global state too.
         socketio.emit('game_state_update', {'is_registration_open': state.is_registration_open, 'is_game_started': state.is_game_started, 'current_turn': state.current_turn}, room=sid)
    else:
         emit('game_event', {"msg": f"Cán bộ {get_session_name(p.name)} đã nhậm chức."}, room='game_room')
         socketio.emit('game_state_update', {'is_registration_open': state.is_registration_open, 'is_game_started': state.is_game_started, 'current_turn': state.current_turn}, room=sid)

@socketio.on('submit_choice')
def handle_choice(data):
    sid = request.sid
    p = Player.query.filter_by(sid=sid).first()
    state = get_global_state()
    
    if not p or p.is_banned or p.turn > state.max_turns:
        return

    scenario = SCENARIOS[p.turn-1]
    impact = scenario['impact_a'] if data['choice'] == 'A' else scenario['impact_b']
    
    # Update Stats
    # Update Stats (Clamped 0-100)
    p.i = max(0, min(100, p.i + impact['i']))
    p.e = max(0, min(100, p.e + impact['e']))
    p.t = max(0, min(100, p.t + impact['t']))
    p.h = max(0, min(100, p.h + impact['h']))

    # Additive Score Logic (Only gains)
    score_gain = 0
    if impact['i'] > 0: score_gain += impact['i']
    if impact['e'] > 0: score_gain += impact['e']
    if impact['t'] > 0: score_gain += impact['t']
    
    p.score += score_gain
    
    # SYNC LOGIC: Just record choice and wait
    scenario = SCENARIOS[p.turn-1]
    impact = scenario['impact_a'] if data['choice'] == 'A' else scenario['impact_b']
    
    # Store temporary impact or just apply it but don't show next turn?
    # Better: Apply stats immediately so they see "Effect" but stay on same turn until Admin moves.
    
    
    p.choice_submitted = True
    db.session.commit()

    # Clean Name for emit
    p_dict = p.to_dict()
    p_dict['name'] = get_session_name(p.name)

    emit('player_update', p_dict)
    emit('game_event', {"msg": f"Cán bộ {get_session_name(p.name)} đã ra quyết định. Chờ các đồng chí khác..."}, room='game_room')
    
    board = get_leaderboard()
    emit('leaderboard_update', board, room='game_room')
    socketio.emit('admin_update', {}, room='game_room')

@app.route('/admin/set_turns', methods=['POST'])
def admin_set_turns():
    from flask import session
    if not session.get('admin_logged_in'): return redirect(url_for('admin_login'))
    
    state = get_global_state()
    try:
        mt_val = request.form.get('max_turns')
        if mt_val:
            state.max_turns = int(mt_val)
            socketio.emit('game_event', {"msg": f"ADMIN: Đã điều chỉnh nhiệm kỳ thành {state.max_turns} lượt!"}, room='game_room')
            # SYNC FRONTEND
            socketio.emit('game_state_update', {'max_turns': state.max_turns}, room='game_room')
    except:
        pass
    db.session.commit()
    return redirect(url_for('admin'))

@app.route('/admin/next_turn', methods=['POST'])
def admin_next_turn():
    from flask import session
    if not session.get('admin_logged_in'): return redirect(url_for('admin_login'))
    
    state = get_global_state()
    
    # 1. CHECK END GAME
    if state.current_turn >= state.max_turns:
        # END GAME LOGIC
        all_players = Player.query.filter(Player.name.like(f"%_{state.session_id}")).all()
        
        # Sort by Score
        # For simplicity, filter out banned or rank them last
        ranking = []
        for p in all_players:
             ranking.append(p)
        
        ranking.sort(key=lambda x: x.score, reverse=True)
        
        winners = []
        titles = ["CHIẾN SĨ THI ĐUA", "LAO ĐỘNG TIÊN TIẾN", "CÁN BỘ GƯƠNG MẪU"]
        
        for i, p in enumerate(ranking[:3]):
            winners.append({
                "rank": i+1,
                "name": get_session_name(p.name),
                "score": p.score,
                "title": titles[i] if i < 3 else ""
            })
            
        socketio.emit('game_over', {"winners": winners}, room='game_room')
        socketio.emit('game_event', {"msg": "🏁 NHIỆM KỲ KẾT THÚC! Đang công bố kết quả..."}, room='game_room')
        return redirect(url_for('admin'))
    
    current_turn = state.current_turn
    
    # 2. Check for Inspection Logic
    # Dynamic Odds: Every 5 turns
    is_inspection_turn = (current_turn % 5 == 0)
    
    players = Player.query.filter(Player.name.like(f"%_{state.session_id}")).all()
    inspection_happened = False
    
    if is_inspection_turn and random.random() < 0.4: # 40% chance on milestone turns
        inspection_happened = True
        socketio.emit('game_event', {"msg": "⚠️ THANH TRA ĐỘT XUẤT! TOÀN HỆ THỐNG ĐÓNG BĂNG!"}, room='game_room')
        # Check each player
        for p in players:
            msg = ""
            if p.t > 60 and p.h < 30:
                p.t = min(100, p.t + 10)
                msg = f"Tuyên dương {get_session_name(p.name)} (T+10)"
            elif p.h > 70:
                # Check Immunity
                cards = p.cards.split(",") if p.cards else []
                if "Immunity" in cards:
                     # Auto use logic
                     cards.remove("Immunity")
                     p.cards = ",".join(cards)
                     p.h = 50 # Reset H to safe
                     msg = f"🛡️ {get_session_name(p.name)} dùng KIM BÀI thoát án kỷ luật! (H=50)"
                     socketio.emit('player_update', p.to_dict(), room=p.sid)
                else: 
                     p.is_banned = True
                     msg = f"Khai trừ {get_session_name(p.name)}!"
            elif p.h > 50:
                p.t = max(0, p.t - 20)
                p.i = max(0, p.i - 20)
                p.h = min(100, p.h + 10)
                msg = f"Kỷ luật {get_session_name(p.name)}"
            else:
                p.t = max(0, p.t - 10)
                msg = f"Nhắc nhở {get_session_name(p.name)}"
            
            if msg: socketio.emit('game_event', {"msg": msg}, room='game_room')

    # 3. Advance Turn
    state.current_turn += 1
    
    # 4. Drops and Reset Flags
    for p in players:
        p.turn = state.current_turn
        p.choice_submitted = False
        # Drop Card (30%)
        new_card = drop_random_card(p)
        if new_card:
             socketio.emit('game_event', {"msg": f"{get_session_name(p.name)} nhặt được {new_card}"}, room='game_room')
        
        p_dict = p.to_dict()
        p_dict['name'] = get_session_name(p.name)
        socketio.emit('player_update', p_dict, room=p.sid)

    db.session.commit()
    socketio.emit('game_state_update', {'current_turn': state.current_turn}, room='game_room')
    socketio.emit('game_event', {"msg": f"BẮT ĐẦU LƯỢT {state.current_turn}"}, room='game_room')
    
    return redirect(url_for('admin'))

@socketio.on('heartbeat')
def handle_heartbeat():
    sid = request.sid
    p = Player.query.filter_by(sid=sid).first()
    if p:
        p.last_active = time.time()
        db.session.commit()
        # Optional: Broadcast active status to admin? Too spammy. Admin can poll/refresh.

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    socketio.run(app, debug=True, port=5000)
