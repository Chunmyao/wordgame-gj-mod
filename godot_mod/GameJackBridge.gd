extends Node
# GameJack v0.3 minimal probe + semantic-native bridge for Word Game: Episode 0 (Godot 3.3.2)

const PROTOCOL_VERSION = "0.3"
const LISTEN_PORT = 8769
const LOG_PATH = "C:/Users/chunmyao/Projects/GameJack/wordgame-gj-mod/gj_bridge.log"

var _server = null
var _peers = {} # peer_id -> {role, seat_id, seat_token, spectator_view, joined}
var _seat_token = ""
var _seat_peer_id = -1
var _frame_id = 0
var _last_state_sig = ""
var _pending_events = []
var _held_actions = {} # action_name -> frames_remaining
var _pull_locked = false
var _pending_push_frames = 0
var _pending_settle_max = 0
var _pending_idle_accept = false
var _last_push_ms = 0
var _push_interval_ms = 120
var _prev_pos = null
var _prev_dir = null
var _prev_map_name = null
var _prev_mode = null
var _prev_powers = {}
var _seen_action_ids = {}

const RULES_SUMMARY = "《文字游戏：第零章》：汉字网格解谜游戏。主角为「Ｍ」，空位为「＿」。方向使用 down(2)/left(4)/right(6)/up(8)；首次换向会先转身，再次同向移动。交互动作按当前场景与已解锁能力动态开放（如 accept 交互/翻页、backspace 删字、pull_lock/unlock 拉字、ctrl_z 回溯、esc 菜单）。仅包含人眼可见的字符、颜色、高亮与动画状态。"

func _log(msg):
	var f = File.new()
	if f.file_exists(LOG_PATH):
		f.open(LOG_PATH, File.READ_WRITE)
		f.seek_end()
	else:
		f.open(LOG_PATH, File.WRITE)
	if f.is_open():
		f.store_line("[%d] %s" % [OS.get_ticks_msec(), str(msg)])
		f.close()

func _ready():
	pause_mode = Node.PAUSE_MODE_PROCESS
	_log("GameJackBridge _ready() started! Godot=%s" % str(Engine.get_version_info()))
	_seat_token = _gen_token("tok")
	_server = WebSocketServer.new()
	_server.connect("client_connected", self, "_on_client_connected")
	_server.connect("client_disconnected", self, "_on_client_disconnected")
	_server.connect("client_close_request", self, "_on_client_close_request")
	_server.connect("data_received", self, "_on_data_received")
	var err = _server.listen(LISTEN_PORT)
	if err != OK:
		_log("ERROR: WebSocketServer.listen(%d) failed with err=%d" % [LISTEN_PORT, err])
		return
	_log("WebSocketServer listening on ws://127.0.0.1:%d" % LISTEN_PORT)
	get_tree().connect("idle_frame", self, "_on_idle_frame")
	set_process(true)

func _gen_token(prefix):
	randomize()
	return "%s_%08x%08x" % [prefix, randi(), randi()]

func _on_idle_frame():
	if _pending_idle_accept:
		_pending_idle_accept = false
		Input.action_release("ui_accept")
		_emit_action_event("ui_accept", false)
		Input.action_press("ui_accept")
		_held_actions["ui_accept"] = 2
		_log("idle_frame: triggered ui_accept for esc_hint_wait")

func _process(_delta):
	if _server != null and _server.is_listening():
		_server.poll()

	_tick_held_actions()
	_sync_pull_lock_guard()

	if _pending_push_frames > 0 or _pending_settle_max > 0:
		if _pending_push_frames > 0:
			_pending_push_frames -= 1
		if _pending_settle_max > 0:
			_pending_settle_max -= 1
		if _pending_push_frames == 0:
			var mi = _get_mode_info()
			if mi.mode == "transition" and mi.reason == "player_busy" and _pending_settle_max > 0:
				return
			_pending_settle_max = 0
			_last_push_ms = OS.get_ticks_msec()
			_maybe_push_state(true)
			return

	var now = OS.get_ticks_msec()
	if now - _last_push_ms >= _push_interval_ms:
		_last_push_ms = now
		_maybe_push_state(false)

func _tick_held_actions():
	var to_release = []
	for act in _held_actions.keys():
		_held_actions[act] -= 1
		if _held_actions[act] <= 0:
			to_release.append(act)
	for act in to_release:
		_held_actions.erase(act)
		Input.action_release(act)
		_emit_action_event(act, false)

func _emit_action_event(action_name, pressed):
	var ev = InputEventAction.new()
	ev.action = action_name
	ev.pressed = pressed
	Input.parse_input_event(ev)

func _tap_action(action_name, hold_frames = 3):
	if _held_actions.has(action_name):
		Input.action_release(action_name)
		_emit_action_event(action_name, false)
	_emit_action_event(action_name, true)
	_held_actions[action_name] = hold_frames

func _set_pull_lock(locked):
	if locked == _pull_locked:
		return
	_pull_locked = locked
	_emit_action_event("ui_alt", locked)

func _sync_pull_lock_guard():
	if not _pull_locked:
		return
	if not Global.player_status.get("has_push_power", false):
		_set_pull_lock(false)
		return
	var cur_mode = _get_mode_info().mode
	if cur_mode != "map_explore" and cur_mode != "transition":
		_set_pull_lock(false)

func _on_client_connected(id, _protocol):
	_log("client_connected id=%d" % id)
	_peers[id] = {
		"role": "none",
		"seat_id": "",
		"seat_token": "",
		"spectator_view": "public",
		"joined": false
	}

func _on_client_disconnected(id, _was_clean):
	_log("client_disconnected id=%d" % id)
	if id == _seat_peer_id:
		_seat_peer_id = -1
	_peers.erase(id)

func _on_client_close_request(id, _code, _reason):
	_log("client_close_request id=%d" % id)

func _send_json(id, payload):
	if _server == null or not _server.has_peer(id):
		return
	var peer = _server.get_peer(id)
	peer.set_write_mode(WebSocketPeer.WRITE_MODE_TEXT)
	peer.put_packet(to_json(payload).to_utf8())

func _on_data_received(id):
	var pkt = _server.get_peer(id).get_packet()
	var text = pkt.get_string_from_utf8()
	var parsed = JSON.parse(text)
	if parsed.error != OK or typeof(parsed.result) != TYPE_DICTIONARY:
		_send_json(id, {"type": "error", "error": "invalid_json", "detail": "Payload must be valid JSON object."})
		return
	var msg = parsed.result
	var mtype = str(msg.get("type", ""))
	match mtype:
		"join":
			_handle_join(id, msg)
		"spectate":
			_handle_spectate(id, msg)
		"get_state":
			_handle_get_state(id, msg)
		"semantic_action":
			_handle_action(id, msg)
		"ping":
			_send_json(id, {"type": "pong", "ts": OS.get_ticks_msec()})
		_:
			_send_json(id, {"type": "error", "error": "unknown_type", "detail": "Unsupported message type: " + mtype})

func _check_protocol_major(ver):
	var s = str(ver)
	return s.begins_with("0.") or s == ""

func _handle_join(id, msg):
	var proto = str(msg.get("protocol", PROTOCOL_VERSION))
	if not _check_protocol_major(proto):
		_send_json(id, {"type": "error", "error": "unsupported_protocol", "detail": "Expected 0.x"})
		return
	var req_token = str(msg.get("seat_token", ""))
	if req_token != "" and req_token != _seat_token:
		_send_json(id, {"type": "error", "error": "invalid_seat_token", "detail": "seat_token does not match active seat."})
		return
	# Take over old connection if any
	if _seat_peer_id != -1 and _seat_peer_id != id and _server.has_peer(_seat_peer_id):
		_server.disconnect_peer(_seat_peer_id, 1000, "taken_over")
		_peers.erase(_seat_peer_id)
	_seat_peer_id = id
	_peers[id] = {
		"role": "player",
		"seat_id": "player_1",
		"seat_token": _seat_token,
		"spectator_view": "",
		"joined": true
	}
	_send_json(id, {
		"type": "joined",
		"protocol": PROTOCOL_VERSION,
		"seat_id": "player_1",
		"seat_token": _seat_token,
		"rules_summary": RULES_SUMMARY
	})
	_push_frame_to_peer(id, true)

func _handle_spectate(id, msg):
	var proto = str(msg.get("protocol", PROTOCOL_VERSION))
	if not _check_protocol_major(proto):
		_send_json(id, {"type": "error", "error": "unsupported_protocol", "detail": "Expected 0.x"})
		return
	# Strictly downgrade omniscient requests to public to uphold Information Parity
	_peers[id] = {
		"role": "spectator",
		"seat_id": "",
		"seat_token": "",
		"spectator_view": "public",
		"joined": true
	}
	_send_json(id, {
		"type": "spectating",
		"protocol": PROTOCOL_VERSION,
		"spectator_view": "public"
	})
	_push_frame_to_peer(id, true)

func _handle_get_state(id, _msg):
	if not _peers.has(id) or not _peers[id].joined:
		_send_json(id, {"type": "error", "error": "not_joined", "detail": "Join or spectate first."})
		return
	_push_frame_to_peer(id, true)

func _get_current_scene_name():
	var cur = get_tree().current_scene
	if cur == null:
		return ""
	return cur.name

func _is_esc_hint_waiting_accept():
	if EscMenu == null or not EscMenu.has_node("Container/提示"):
		return false
	var container = EscMenu.get_node("Container/提示")
	var cnt = container.get_child_count()
	if cnt == 0:
		return false
	var last = container.get_child(cnt - 1)
	return last != null and last.get("text") != null and str(last.get("text")) == "▼"

func _get_mode_info():
	var scene_name = _get_current_scene_name()
	var cur = get_tree().current_scene
	if scene_name == "TitleScreen" and cur != null:
		if not cur.get("is_ready"):
			return {"mode": "transition", "reason": "title_intro", "stale": true}
		if cur.get("is_in_leave_menu"):
			return {"mode": "title_leave", "reason": "", "stale": false}
		if cur.get("is_in_setting_menu"):
			return {"mode": "title_settings", "reason": "", "stale": false}
		return {"mode": "title_menu", "reason": "", "stale": false}

	if EscMenu != null and EscMenu.is_open:
		if EscMenu.is_menu_animating():
			return {"mode": "transition", "reason": "esc_menu_animating", "stale": true}
		if EscMenu.is_typing:
			if _is_esc_hint_waiting_accept():
				return {"mode": "esc_hint_wait", "reason": "", "stale": false}
			return {"mode": "esc_hint_typing", "reason": "hint_typing", "stale": true}
		if EscMenu.get("is_in_exit_dialog"):
			return {"mode": "esc_exit_dialog", "reason": "", "stale": false}
		return {"mode": "esc_menu", "reason": "", "stale": false}

	if Typewriter != null and Typewriter.is_running():
		if Typewriter.wait_for_accept:
			return {"mode": "dialogue_wait", "reason": "", "stale": false}
		return {"mode": "dialogue_typing", "reason": "typewriter_running", "stale": true}

	var gmap = Global.game_map if Global != null else null
	if gmap != null and is_instance_valid(gmap):
		if gmap.is_any_event_running():
			return {"mode": "cutscene", "reason": "event_running", "stale": true}
		var player = gmap.player
		if player != null and is_instance_valid(player):
			if not player.can_move() or player.isMoving() or player.isCooldowning():
				return {"mode": "transition", "reason": "player_busy", "stale": true}
			return {"mode": "map_explore", "reason": "", "stale": false}

	return {"mode": "transition", "reason": "scene_loading", "stale": true}

func _build_available_actions(mode_info):
	var mode = mode_info.mode
	var actions = []
	if mode == "title_menu":
		actions.append({"action": "left", "label": "向左选择", "desc": "切换标题菜单选项。", "params": {}})
		actions.append({"action": "right", "label": "向右选择", "desc": "切换标题菜单选项。", "params": {}})
		actions.append({"action": "accept", "label": "确认", "desc": "确认当前选中的菜单项。", "params": {}})
		actions.append({"action": "cancel", "label": "退出菜单", "desc": "打开离开确认菜单。", "params": {}})
		return actions
	if mode == "title_settings" or mode == "title_leave" or mode == "esc_menu" or mode == "esc_exit_dialog":
		actions.append({"action": "up", "label": "向上", "desc": "向上移动菜单光标。", "params": {}})
		actions.append({"action": "down", "label": "向下", "desc": "向下移动菜单光标。", "params": {}})
		actions.append({"action": "accept", "label": "确认", "desc": "确认当前选项。", "params": {}})
		actions.append({"action": "cancel", "label": "返回", "desc": "关闭或返回上一级菜单。", "params": {}})
		return actions
	if mode == "esc_hint_wait":
		actions.append({"action": "accept", "label": "确认提示", "desc": "确认提示末尾 ▼，返回暂停菜单。", "params": {}})
		return actions
	if mode == "dialogue_wait":
		actions.append({"action": "accept", "label": "继续对话", "desc": "确认 ▼ 并推进当前对白。", "params": {}})
		return actions
	if mode == "map_explore":
		actions.append({"action": "move", "label": "转身或移动", "desc": "向指定方向转身或前进一步（若朝向不同则先转身）。", "params": {
			"direction": {"type": "enum", "values": ["up", "down", "left", "right"]}
		}})
		actions.append({"action": "accept", "label": "交互", "desc": "与面前的文字或物体交互。", "params": {}})
		if Global.player_status.get("has_backspace_power", false):
			actions.append({"action": "backspace", "label": "删字", "desc": "使用杜尔之剑删除面前的文字。", "params": {}})
		if Global.player_status.get("has_push_power", false):
			if _pull_locked:
				actions.append({"action": "pull_unlock", "label": "松开拉字", "desc": "释放 ui_alt，结束拉字锁定。", "params": {}})
			else:
				actions.append({"action": "pull_lock", "label": "锁定拉字", "desc": "持续按住 ui_alt，锁定面前可拉动的文字；随后可分步调用 move 拉动，完成后调用 pull_unlock。", "params": {}})
		if Global.player_status.get("has_ctrl_z_power", false):
			actions.append({"action": "undo", "label": "回溯", "desc": "使用安度药水重置当前动作（Ctrl+Z）。", "params": {}})
		actions.append({"action": "menu", "label": "打开菜单", "desc": "打开 Esc 暂停与提示菜单。", "params": {}})
		actions.append({"action": "wait", "label": "等待", "desc": "保持原地等待状态更新。", "params": {}})
		return actions
	# Transition / typing / cutscene
	actions.append({"action": "wait", "label": "等待", "desc": "当前正在演出或过渡中，请等待完成。", "params": {}})
	return actions

func _color_hex(c):
	if typeof(c) != TYPE_COLOR:
		return "#ffffff"
	return "#%02x%02x%02x" % [int(round(c.r * 255.0)), int(round(c.g * 255.0)), int(round(c.b * 255.0))]

func _build_world_state(mode_info):
	var world = {
		"status": "playing",
		"mode": mode_info.mode,
		"stale": mode_info.stale,
		"scene": _get_current_scene_name()
	}
	if mode_info.reason != "":
		world["transition_reason"] = mode_info.reason

	var cur = get_tree().current_scene
	if world.scene == "TitleScreen" and cur != null:
		var has_save = cur.has_save_file()
		var opts = ["開始冒險", "繼續冒險", "調整設定", "願望清單"] if has_save else ["開始冒險", "調整設定", "願望清單"]
		if Global.no_steam and opts.size() > 0 and opts[opts.size() - 1] == "願望清單":
			opts.pop_back()
		world["ui"] = {
			"kind": mode_info.mode,
			"options": opts,
			"selected_index": int(cur.get("now_option_index")) if cur.get("now_option_index") != null else 0,
			"setting_index": int(cur.get("now_setting_index")) if cur.get("now_setting_index") != null else 0
		}
		return world

	if EscMenu != null and EscMenu.is_open:
		var hint_nodes = []
		if EscMenu.has_node("Container/提示"):
			var ht = ""
			for ch in EscMenu.get_node("Container/提示").get_children():
				if ch.get("text") != null:
					ht += str(ch.get("text"))
			if ht != "":
				hint_nodes.append(ht)
		world["ui"] = {
			"kind": mode_info.mode,
			"murmur": str(EscMenu.murmur_text),
			"revealed_hints": hint_nodes,
			"selected_index": int(EscMenu.now_select_index),
			"options": ["想找個提示", "繼續冒險", "離開遊戲"]
		}
		return world

	var gmap = Global.game_map if Global != null else null
	if gmap != null and is_instance_valid(gmap):
		world["map_name"] = str(Global.now_map_name)
		world["section_name"] = str(Global.now_game_section) if Global.now_game_section != null else ""

		# Clip strictly to the active 32x18 camera viewport (Information Parity: match human screen)
		var cell_sz = gmap.get_cell_size() if gmap.has_method("get_cell_size") else Vector2(60, 60)
		var cell_w = float(cell_sz.x) if cell_sz.x > 0 else 60.0
		var cell_h = float(cell_sz.y) if cell_sz.y > 0 else 60.0
		var vp_w = 32
		var vp_h = 18
		var bx = int(gmap.bound.position.x)
		var by = int(gmap.bound.position.y)
		var bw = int(gmap.bound.size.x)
		var bh = int(gmap.bound.size.y)
		var vp_x = bx
		var vp_y = by
		if gmap.player != null and is_instance_valid(gmap.player) and gmap.player.has_node("Camera"):
			var cam = gmap.player.get_node("Camera")
			var cpos = cam.get_camera_position()
			vp_x = int(floor((cpos.x - (vp_w * cell_w) / 2.0) / cell_w + 0.5))
			vp_y = int(floor((cpos.y - (vp_h * cell_h) / 2.0) / cell_h + 0.5))
		if bw <= vp_w:
			vp_x = bx
			vp_w = bw
		else:
			vp_x = int(clamp(vp_x, bx, bx + bw - vp_w))
		if bh <= vp_h:
			vp_y = by
			vp_h = bh
		else:
			vp_y = int(clamp(vp_y, by, by + bh - vp_h))
		var vp_rect = Rect2(vp_x, vp_y, vp_w, vp_h)

		# Build viewport-only visible character grid (never expose off-screen or hidden events)
		var grid_arr = []
		for _gy in range(vp_h):
			var row_chars = []
			for _gx in range(vp_w):
				row_chars.append("＿")
			grid_arr.append(row_chars)

		# Visual-only annotations: color anomalies, rotation, typed/dialog-end tags
		# STRICTLY DO NOT read gmap.sentence_rules or unrevealed event commands/conditions!
		var styled = []
		for ev in get_tree().get_nodes_in_group("events"):
			if not is_instance_valid(ev) or not ev.existing or not ev.visible:
				continue
			if ev.modulate.a <= 0.01:
				continue
			if gmap.has_node("TopLayer") and gmap.get_node("TopLayer").is_a_parent_of(ev):
				continue
			var pos = ev.nowPos
			if not vp_rect.has_point(pos):
				continue
			var lx = int(pos.x) - vp_x
			var ly = int(pos.y) - vp_y
			if ev.text and ly >= 0 and ly < vp_h and lx >= 0 and lx < vp_w:
				grid_arr[ly][lx] = str(ev.text)
			var col = "#ffffff"
			if ev.has_node("WordSprite"):
				var ws = ev.get_node("WordSprite")
				if ws.get("text_color") != null:
					col = _color_hex(ws.get("text_color"))
			var rot = int(ev.get("center_rotation")) if ev.get("center_rotation") != null else 0
			var is_typed = ev.is_in_group("typed")
			var is_end = ev.is_in_group("dialog-end-icon")
			if col != "#ffffff" or rot != 0 or is_typed or is_end:
				styled.append({
					"x": int(pos.x),
					"y": int(pos.y),
					"char": str(ev.text),
					"color": col,
					"rotation": rot,
					"typed": is_typed,
					"dialog_end": is_end
				})

		if gmap.player != null and is_instance_valid(gmap.player) and vp_rect.has_point(gmap.player.nowPos):
			var plx = int(gmap.player.nowPos.x) - vp_x
			var ply = int(gmap.player.nowPos.y) - vp_y
			if ply >= 0 and ply < vp_h and plx >= 0 and plx < vp_w:
				grid_arr[ply][plx] = "Ｍ"

		var rows = []
		for r in grid_arr:
			var line = ""
			for ch in r:
				line += str(ch)
			rows.append(line)
		world["grid_rows"] = rows
		world["grid_size"] = {"width": vp_w, "height": vp_h}
		world["viewport"] = {"x": vp_x, "y": vp_y, "width": vp_w, "height": vp_h}
		if styled.size() > 0:
			world["styled_cells"] = styled

		# EffectLayer visible hint boxes clipped to viewport
		if gmap.has_node("EffectLayer"):
			var eff = gmap.get_node("EffectLayer")
			var hints = []
			var etd = eff.get("effects_to_draw")
			if typeof(etd) == TYPE_ARRAY:
				for item in etd:
					if typeof(item) == TYPE_DICTIONARY and item.get("name", "") == "hint":
						var rc = item.get("range")
						if typeof(rc) == TYPE_RECT2:
							var hx = int(rc.position.x / cell_w)
							var hy = int(rc.position.y / cell_h)
							var hw = int(rc.size.x / cell_w)
							var hh = int(rc.size.y / cell_h)
							var hrect = Rect2(hx, hy, hw, hh)
							if vp_rect.intersects(hrect):
								hints.append({"x": hx, "y": hy, "w": hw, "h": hh})
			if hints.size() > 0:
				world["visual_hints"] = hints

		world["sentence_legal_playing"] = gmap.has_played_sentence_legal_animation()
		world["dialogue_waiting"] = (Typewriter != null and Typewriter.is_running() and Typewriter.wait_for_accept)

	return world

func _build_self_public():
	var pub = {
		"powers": {
			"backspace": bool(Global.player_status.get("has_backspace_power", false)),
			"push": bool(Global.player_status.get("has_push_power", false)),
			"split": bool(Global.player_status.get("has_split_power", false)),
			"ctrl_z": bool(Global.player_status.get("has_ctrl_z_power", false))
		}
	}
	var gmap = Global.game_map if Global != null else null
	if gmap != null and is_instance_valid(gmap) and gmap.player != null and is_instance_valid(gmap.player):
		var p = gmap.player
		var dmap = {2: "down", 4: "left", 6: "right", 8: "up"}
		pub["position"] = {"x": int(p.nowPos.x), "y": int(p.nowPos.y)}
		pub["facing"] = dmap.get(int(p.direction), "down")
		pub["pulling"] = bool(p.is_pull_locking_event)
	return pub

func _collect_diff_events(world, pub):
	var evs = []
	var cur_map = world.get("map_name", "")
	if _prev_map_name != null and cur_map != "" and cur_map != _prev_map_name:
		evs.append({"kind": "map_changed", "urgency": "interrupt", "trust": "system", "text": "切换地图: %s -> %s" % [_prev_map_name, cur_map], "data": {"from": _prev_map_name, "to": cur_map}})
	_prev_map_name = cur_map

	var cur_mode = world.get("mode", "")
	if _prev_mode != null and cur_mode != _prev_mode and cur_mode != "transition" and _prev_mode != "transition":
		var urg = "interrupt" if cur_mode in ["dialogue_wait", "esc_hint_wait", "cutscene"] else "background"
		evs.append({"kind": "mode_changed", "urgency": urg, "trust": "system", "text": "模式切换: %s -> %s" % [_prev_mode, cur_mode], "data": {"from": _prev_mode, "to": cur_mode}})
	if cur_mode != "transition":
		_prev_mode = cur_mode

	var powers = pub.get("powers", {})
	for k in powers.keys():
		if _prev_powers.has(k) and bool(_prev_powers[k]) != bool(powers[k]):
			evs.append({"kind": "power_changed", "urgency": "interrupt", "trust": "system", "text": "能力变化: %s=%s" % [k, str(bool(powers[k]))], "data": {"power": k, "enabled": bool(powers[k])}})
	_prev_powers = powers.duplicate()

	if pub.has("position"):
		_prev_pos = pub.position.duplicate()
	if pub.has("facing"):
		_prev_dir = pub.facing
	return evs

func _maybe_push_state(force):
	if _peers.empty():
		return
	var mode_info = _get_mode_info()
	var world = _build_world_state(mode_info)
	var pub = _build_self_public()
	var sig = to_json({"w": world, "p": pub})
	if not force and sig == _last_state_sig:
		return
	_last_state_sig = sig
	var diff_evs = _collect_diff_events(world, pub)
	_frame_id += 1
	var actions = _build_available_actions(mode_info)
	for id in _peers.keys():
		var info = _peers[id]
		if not info.joined:
			continue
		var frame = {
			"type": "semantic_frame",
			"protocol": PROTOCOL_VERSION,
			"frame_id": _frame_id,
			"self": {"id": info.seat_id if info.role == "player" else "spectator", "public": pub, "private": {}},
			"world": world,
			"events": diff_evs,
			"available_actions": actions if info.role == "player" else []
		}
		_send_json(id, frame)

func _push_frame_to_peer(id, _force):
	var info = _peers.get(id, null)
	if info == null or not info.joined:
		return
	var mode_info = _get_mode_info()
	var world = _build_world_state(mode_info)
	var pub = _build_self_public()
	if _frame_id == 0:
		_frame_id = 1
	_last_state_sig = to_json({"w": world, "p": pub})
	var actions = _build_available_actions(mode_info)
	_send_json(id, {
		"type": "semantic_frame",
		"protocol": PROTOCOL_VERSION,
		"frame_id": _frame_id,
		"self": {"id": info.seat_id if info.role == "player" else "spectator", "public": pub, "private": {}},
		"world": world,
		"events": [],
		"available_actions": actions if info.role == "player" else []
	})

func _handle_action(id, msg):
	var info = _peers.get(id, null)
	if info == null or info.role != "player":
		_send_json(id, {"type": "error", "error": "unauthorized", "detail": "Spectators cannot perform actions."})
		return
	var action_id = str(msg.get("action_id", ""))
	if msg.has("seat_token") and str(msg.get("seat_token", "")) != _seat_token:
		_send_json(id, {"type": "action_ack", "action_id": action_id, "ok": false, "error": "seat_invalid", "detail": "Invalid seat_token."})
		return
	if action_id != "" and _seen_action_ids.has(action_id):
		var dup_ack = _seen_action_ids[action_id].duplicate()
		dup_ack["duplicate"] = true
		_send_json(id, dup_ack)
		return
	if msg.has("frame_id") and typeof(msg.get("frame_id")) in [TYPE_INT, TYPE_REAL]:
		if int(msg.get("frame_id")) != _frame_id:
			_send_json(id, {"type": "action_ack", "action_id": action_id, "ok": false, "error": "stale_frame", "detail": "Expected frame_id=%d" % _frame_id})
			return
	var action = str(msg.get("action", ""))
	var params = msg.get("params", {})
	if typeof(params) != TYPE_DICTIONARY:
		params = {}

	var mode_info = _get_mode_info()
	var allowed = _build_available_actions(mode_info)
	var is_allowed = false
	for a in allowed:
		if str(a.get("action", "")) == action:
			is_allowed = true
			break
	if not is_allowed and action != "wait":
		var rej = {"type": "action_ack", "action_id": action_id, "ok": false, "error": "illegal_action", "detail": "Action '%s' is not allowed in mode '%s'" % [action, mode_info.mode], "transitioning": bool(mode_info.stale)}
		if action_id != "":
			_seen_action_ids[action_id] = rej.duplicate()
		_send_json(id, rej)
		return

	var ok = false
	var err_code = ""
	var detail = ""

	match action:
		"wait":
			ok = true
		"left":
			_tap_action("ui_left")
			ok = true
		"right":
			_tap_action("ui_right")
			ok = true
		"up":
			_tap_action("ui_up")
			ok = true
		"down":
			_tap_action("ui_down")
			ok = true
		"accept":
			if mode_info.mode == "esc_hint_wait":
				_pending_idle_accept = true
			else:
				_tap_action("ui_accept")
			ok = true
		"cancel":
			_tap_action("ui_cancel")
			ok = true
		"menu":
			_tap_action("ui_cancel")
			ok = true
		"move":
			var dir = str(params.get("direction", ""))
			if dir in ["up", "down", "left", "right"]:
				_tap_action("ui_" + dir, 4)
				ok = true
			else:
				err_code = "invalid_params"
				detail = "direction must be one of up/down/left/right"
		"backspace":
			if Global.player_status.get("has_backspace_power", false):
				_tap_action("ui_delete")
				ok = true
			else:
				err_code = "illegal_action"
				detail = "backspace power not unlocked"
		"pull_lock":
			if Global.player_status.get("has_push_power", false):
				_set_pull_lock(true)
				ok = true
			else:
				err_code = "illegal_action"
				detail = "push/pull power not unlocked"
		"pull_unlock":
			_set_pull_lock(false)
			ok = true
		"undo":
			if Global.player_status.get("has_ctrl_z_power", false):
				_emit_action_event("ui_ctrl", true)
				_emit_action_event("ui_z", true)
				_held_actions["ui_ctrl"] = 3
				_held_actions["ui_z"] = 3
				ok = true
			else:
				err_code = "illegal_action"
				detail = "ctrl_z power not unlocked"
		_:
			err_code = "illegal_action"
			detail = "Unsupported action: " + action

	var ack = {
		"type": "action_ack",
		"action_id": action_id,
		"ok": ok,
		"transitioning": bool(mode_info.stale)
	}
	if not ok:
		ack["error"] = err_code
		ack["detail"] = detail
	if action_id != "":
		_seen_action_ids[action_id] = ack.duplicate()
	_send_json(id, ack)
	if ok:
		if action == "wait":
			_maybe_push_state(true)
		else:
			_pending_push_frames = 3
			_pending_settle_max = 24
