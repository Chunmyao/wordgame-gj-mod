extends Node
# GameJack v0.3 minimal probe + semantic-native bridge for Word Game: Episode 0 (Godot 3.3.2)

const PROTOCOL_VERSION = "0.3"
const LISTEN_PORT = 8769
const DEFAULT_LOG_PATH = "user://gj_bridge.log"
const MAX_LOG_BYTES = 2097152
const WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
const MAX_WS_HEADER_BYTES = 16384
const MAX_WS_MESSAGE_BYTES = 1048576
const WS_HANDSHAKE_TIMEOUT_MS = 5000

var _log_path = DEFAULT_LOG_PATH

var _tcp_server = null
var _ws_conns = {} # conn_id -> {id, stream, state, buf, frag_opcode, frag_buf, created_ms}
var _next_conn_id = 1
var _peers = {} # peer_id -> {role, seat_id, seat_token, spectator_view, joined}
var _seat_token = ""
var _seat_peer_id = -1
var _frame_id = 0
var _last_critical_frame_id = 0
var _last_state_sig = ""
var _pending_events = []
var _held_actions = {} # action_name -> frames_remaining
var _pull_locked = false
var _settle_active = false
var _settle_min_frames = 0
var _settle_max_frames = 0
var _settle_stable_frames = 0
var _settle_action = ""
var _pending_idle_accept = false
var _last_push_ms = 0
var _push_interval_ms = 33
var _stale_push_interval_ms = 66
var _last_pushed_mode = ""
var _last_pushed_stale = false
var _last_pushed_grid_sig = ""
var _last_pushed_map = ""
var _pending_ack = null
var _prev_pos = null
var _prev_dir = null
var _prev_map_name = null
var _prev_mode = null
var _prev_powers = {}
var _prev_shake = false
var _prev_sentence_legal = false
var _prev_esc_hint = false
var _prev_backspace_fail = false
var _prev_highlight_sig = ""
var _prev_glow_sig = ""
var _prev_ending_video = false
var _prev_ending_cue_idx = -1
var _prev_eye_opening = false
var _prev_save_hint = false
var _prev_sprite_anim_sig = ""
var _pending_pull_check = 0
var _pull_failed_flag = false
var _pull_auto_unlocked_flag = false
var _saw_push_anim = false
var _saw_backspace_fail = false
var _last_settled_action = ""
var _action_before_pos = null
var _action_before_facing = ""
var _action_before_mode = ""
var _event_running_frames = 0
var _prev_bgm = ""
var _seen_se_ids = {}
var _recent_se_queue = []
var _seen_action_ids = {}

const RULES_SUMMARY = "《文字游戏：第零章》：汉字网格解谜游戏。主角为「我」（致谢页为「你」，精确坐标见 self.position），空位为「＿」。方向使用 down(2)/left(4)/right(6)/up(8)。换向规则：向与当前 facing 不同的方向执行 move 时，第 1 次仅原地转身不位移，需多算 1 步 move 才能前进（例如朝左时向右走 3 格需 4 次 move(right)）。交互距离：accept/backspace/pull_lock 仅对紧邻面前 1 格（self.facing_char）生效，无法隔着空位「＿」交互，请先紧贴目标并确认 facing_char 非「＿」。画面中走动的单字（如镇民）是可面向按 accept 交谈、且会挡路的人物。仅包含人眼可见的字符、颜色、高亮与动画状态。"

const ENDING_VIDEO_CUES = [
	{"t": 0.0, "end": 7.4, "sc": "「继续往前走吧，看好你。」", "tc": "「繼續往前走吧，看好你。」"},
	{"t": 12.5, "end": 15.0, "sc": "「怎么……」「我怎么会……」", "tc": "「怎麼……」「我怎麼會……」"},
	{"t": 36.0, "end": 41.5, "sc": "「四千三百九十六号勇者，死了……？」\n黑暗之中，诗人抬起头，望向无尽虚空的深渊。", "tc": "「四千三百九十六號勇者，死了……？」\n黑暗之中，詩人抬起頭，望向無盡虛空的深淵。"},
	{"t": 42.2, "end": 48.9, "sc": "贝克斯贝斯之剑、杜尔手套、四目头盔都不见了，\n空气里，弥漫着一股希望消蚀的气息。", "tc": "貝克斯貝斯之劍、杜爾手套、四目頭盔都不見了，\n空氣裡，瀰漫著一股希望消蝕的氣息。"},
	{"t": 49.0, "end": 54.9, "sc": "「魔龙竟找到了勇者之村，」诗人喃喃自语：\n「还派来双头巨人，夺走勇者的三件圣器……」", "tc": "「魔龍竟找到了勇者之村，」詩人喃喃自語：\n「還派來雙頭巨人，奪走勇者的三件聖器……」"},
	{"t": 58.0, "end": 62.9, "sc": "「四千三百九十六次征途，莫非只是一场空？」", "tc": "「四千三百九十六次征途，莫非只是一場空？」"},
	{"t": 64.0, "end": 69.9, "sc": "一阵寒凉的风吹来，吹落诗人噙在眼里的一滴泪。", "tc": "一陣寒涼的風吹來，吹落詩人噙在眼裡的一滴淚。"},
	{"t": 74.6, "end": 81.9, "sc": "「不！」诗人凝视泪珠里自己的倒影，接着说：\n「勇者的精神永远不会消失。不会！绝不！」", "tc": "「不！」詩人凝視淚珠裡自己的倒影，接著說：\n「勇者的精神永遠不會消失。不會！絕不！」"},
	{"t": 82.9, "end": 89.5, "sc": "「识字勇者依然存在世上某个角落，」诗人说：\n「勇者之村外，肯定有继承勇者精神的识字者。」", "tc": "「識字勇者依然存在世上某個角落，」詩人說：\n「勇者之村外，肯定有繼承勇者精神的識字者。」"},
	{"t": 90.5, "end": 99.0, "sc": "「他将夺回圣器、击溃魔龙、解救苍生。」\n「他，就是第四千三百九十七号勇者！」", "tc": "「他將奪回聖器、擊潰魔龍、解救蒼生。」\n「他，就是第四千三百九十七號勇者！」"},
	{"t": 99.9, "end": 108.7, "sc": "诗人从勇者的尸骸中翻出安度药水，收进长袍中，\n拍拍肩上的尘土，踏上寻找继任勇者的旅程。", "tc": "詩人從勇者的屍骸中翻出安度藥水，收進長袍中，\n拍拍肩上的塵土，踏上尋找繼任勇者的旅程。"},
	{"t": 150.1, "end": 158.0, "sc": "四千三百九十七号勇者，你准备好了吗？", "tc": "四千三百九十七號勇者，你準備好了嗎？"}
]

# Pass 0 static background character grids for maps whose walls/props are baked into a static PNG Sprite
const STATIC_BG_GRIDS = {
	"broken_house": [
		"牆牆牆爿嗇牆爿嗇牆爿嗇牆牆牆牆牆爿爿嗇牆牆牆爿嗇牆牆牆牆牆牆爿嗇",
		"爿嗇牆爿爿嗇牆爿爿嗇牆牆牆牆爿爿嗇牆牆爿嗇爿嗇牆牆爿爿嗇爿嗇爿牆",
		"牆牆爿嗇牆牆牆牆牆爿嗇牆牆爿嗇牆牆牆牆牆爿爿爿嗇牆牆牆爿嗇爿嗇牆",
		"牆＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿牆",
		"嗇＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿牆",
		"牆＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿爿",
		"牆＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿嗇",
		"牆＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿嗇",
		"牆＿＿＿椅＿椅＿椅＿＿＿＿＿＿＿＿＿＿＿＿＿＿椅＿椅＿椅＿＿＿牆",
		"嗇＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿牆",
		"牆＿椅＿桌桌桌＿桌＿椅＿＿＿＿＿＿＿＿＿＿椅＿桌桌桌＿桌＿椅＿牆",
		"牆＿＿＿桌＿＿桌桌＿＿＿＿＿＿＿＿＿＿＿＿＿＿桌桌＿桌桌＿＿＿牆",
		"牆＿椅＿＿桌桌桌桌＿椅＿＿＿＿＿＿＿＿＿＿椅＿桌＿桌桌桌＿椅＿牆",
		"牆＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿嗇",
		"爿＿＿＿椅＿椅＿椅＿＿＿＿＿＿＿＿＿＿＿＿＿＿椅＿椅＿椅＿＿＿牆",
		"嗇＿＿＿＿＿＿＿＿＿＿花盆＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿牆",
		"牆＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿牆",
		"爿嗇牆牆牆爿嗇牆牆牆牆牆牆牆牆嗇門牆牆牆牆爿嗇牆牆牆牆牆牆爿嗇牆"
	],
	"map0001-5": [
		"牆＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿",
		"牆＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿",
		"牆＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿",
		"牆＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿",
		"牆＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿",
		"牆＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿",
		"牆＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿",
		"牆＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿",
		"牆＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿",
		"牆＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿",
		"牆＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿",
		"牆＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿",
		"牆＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿",
		"牆＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿",
		"牆＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿",
		"牆＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿",
		"牆＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿",
		"牆＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿＿"
	]
}

func _rotate_log_if_needed():
	var f = File.new()
	if f.file_exists(_log_path) and f.open(_log_path, File.READ) == OK:
		var sz = f.get_len()
		f.close()
		if sz > MAX_LOG_BYTES:
			var d = Directory.new()
			var prev_path = _log_path + ".prev"
			if d.file_exists(prev_path):
				d.remove(prev_path)
			d.rename(_log_path, prev_path)

func _log(msg):
	var f = File.new()
	if f.file_exists(_log_path):
		f.open(_log_path, File.READ_WRITE)
		f.seek_end()
	else:
		f.open(_log_path, File.WRITE)
	if f.is_open():
		f.store_line("[%d] %s" % [OS.get_ticks_msec(), str(msg)])
		f.close()

func _ready():
	pause_mode = Node.PAUSE_MODE_PROCESS
	var env_log = OS.get_environment("GJ_LOG_PATH")
	if env_log != "":
		_log_path = env_log
	_rotate_log_if_needed()
	_log("GameJackBridge _ready() started! Godot=%s" % str(Engine.get_version_info()))
	_seat_token = _gen_token("tok")
	_tcp_server = TCP_Server.new()
	var err = _tcp_server.listen(LISTEN_PORT, "127.0.0.1")
	if err != OK:
		_log("ERROR: TCP_Server.listen(%d, 127.0.0.1) failed with err=%d" % [LISTEN_PORT, err])
		return
	_log("RFC 6455 WebSocket server listening on ws://127.0.0.1:%d (Origin guard enabled)" % LISTEN_PORT)
	get_tree().connect("idle_frame", self, "_on_idle_frame")
	set_process(true)
	set_physics_process(true)

func _gen_token(prefix):
	randomize()
	return "%s_%08x%08x" % [prefix, randi(), randi()]

func _release_idle_accept():
	Input.action_release("ui_accept")
	_emit_action_event("ui_accept", false)

func _on_idle_frame():
	if _pending_idle_accept:
		_pending_idle_accept = false
		Input.action_release("ui_accept")
		_emit_action_event("ui_accept", false)
		Input.action_press("ui_accept")
		call_deferred("_release_idle_accept")
		_log("idle_frame: triggered ui_accept for esc_hint_wait")

func _physics_process(_delta):
	if _pull_locked and not Input.is_action_pressed("ui_alt"):
		Input.action_press("ui_alt")

	var gmap_ev = Global.game_map if Global != null else null
	if gmap_ev != null and is_instance_valid(gmap_ev) and gmap_ev.is_any_event_running():
		_event_running_frames += 1
	else:
		_event_running_frames = 0

	_tick_held_actions()
	_sync_pull_lock_guard()
	_poll_sound_effects()

	if _settle_active:
		var gmap_s = Global.game_map if Global != null else null
		if gmap_s != null and is_instance_valid(gmap_s) and gmap_s.player != null and is_instance_valid(gmap_s.player):
			for pc_s in gmap_s.player.get_children():
				var pcn = str(pc_s.name)
				if not _saw_push_anim and (pcn == "Push" or pcn.begins_with("@Push@")):
					_saw_push_anim = true
				elif not _saw_backspace_fail and (pcn.begins_with("Backspace_fail") or pcn.find("Backspace_fail") >= 0):
					_saw_backspace_fail = true
		if _settle_max_frames > 0:
			_settle_max_frames -= 1
		if _settle_min_frames > 0:
			_settle_min_frames -= 1
			return
		var inputs_busy = (not _held_actions.empty()) or _pending_pull_check > 0 or _pending_idle_accept
		var mi = _get_mode_info()
		if not inputs_busy and not mi.stale:
			_settle_stable_frames += 1
		else:
			_settle_stable_frames = 0
		var cutscene_ready = (mi.mode == "cutscene" and _settle_max_frames <= 55)
		if _settle_stable_frames >= 2 or cutscene_ready or _settle_max_frames <= 0:
			_last_settled_action = _settle_action
			_settle_active = false
			_settle_action = ""
			_settle_stable_frames = 0
			_last_push_ms = OS.get_ticks_msec()
			_maybe_push_state(true)
			_last_settled_action = ""
			_saw_push_anim = false
			_saw_backspace_fail = false

func _process(_delta):
	_poll_ws_server()

	if _settle_active:
		return

	var now = OS.get_ticks_msec()
	if now - _last_push_ms >= _push_interval_ms:
		var mi_p = _get_mode_info()
		if mi_p.stale and _last_pushed_stale and mi_p.mode == _last_pushed_mode and (now - _last_push_ms) < _stale_push_interval_ms:
			return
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
	if not locked:
		Input.action_release("ui_alt")
	_emit_action_event("ui_alt", locked)

func _sync_pull_lock_guard():
	if _pending_pull_check > 0:
		_pending_pull_check -= 1
		if _pending_pull_check == 0 and _pull_locked:
			var gmap_p = Global.game_map if Global != null else null
			if gmap_p != null and is_instance_valid(gmap_p) and gmap_p.player != null and is_instance_valid(gmap_p.player):
				if not bool(gmap_p.player.is_pull_locking_event):
					_set_pull_lock(false)
					_pull_failed_flag = true
					if not _settle_active:
						_maybe_push_state(true)
	if not _pull_locked:
		return
	if not Global.player_status.get("has_push_power", false):
		_set_pull_lock(false)
		return
	var cur_mode = _get_mode_info().mode
	if cur_mode != "map_explore" and cur_mode != "transition":
		_set_pull_lock(false)
		return
	if _pending_pull_check == 0:
		var gmap_sync = Global.game_map if Global != null else null
		if gmap_sync != null and is_instance_valid(gmap_sync) and gmap_sync.player != null and is_instance_valid(gmap_sync.player):
			if not bool(gmap_sync.player.is_pull_locking_event):
				_set_pull_lock(false)
				_pull_auto_unlocked_flag = true

func _is_noisy_se(se_name):
	var lo = se_name.to_lower()
	for p in ["type_default", "walk_", "step_", "footstep", "cursor", "select", "ui_", "hover", "text_"]:
		if lo.find(p) >= 0:
			return true
	return false

func _record_se_node(node):
	if not is_instance_valid(node):
		return
	var iid = node.get_instance_id()
	if _seen_se_ids.has(iid):
		return
	var st = node.get("stream")
	if st == null or str(st.resource_path) == "":
		return
	if _seen_se_ids.size() > 128:
		_seen_se_ids.clear()
	_seen_se_ids[iid] = true
	var sname = str(st.resource_path).get_file().get_basename()
	if sname == "" or _is_noisy_se(sname):
		return
	if _recent_se_queue.size() < 6 and not _recent_se_queue.has(sname):
		_recent_se_queue.append(sname)

func _poll_sound_effects():
	if Sound == null:
		return
	if Sound.get("SE_layer") != null and is_instance_valid(Sound.SE_layer):
		for se in Sound.SE_layer.get_children():
			_record_se_node(se)
	for ev in get_tree().get_nodes_in_group("events"):
		if not is_instance_valid(ev) or not ev.existing:
			continue
		for c in ev.get_children():
			if str(c.name).find("PositionSE") >= 0:
				_record_se_node(c)

func _ws_has_peer(id):
	return _ws_conns.has(id) and _ws_conns[id].state == "open"

func _is_allowed_origin(origin):
	var o = str(origin).strip_edges()
	if o == "":
		return true
	var lo = o.to_lower()
	if not lo.begins_with("http://"):
		return false
	var rest = lo.substr(7)
	if rest.find("/") >= 0 or rest.find("?") >= 0 or rest.find("#") >= 0 or rest.find("@") >= 0:
		return false
	var host = rest
	var port_str = ""
	if rest.begins_with("["):
		var close_idx = rest.find("]")
		if close_idx < 0:
			return false
		host = rest.substr(0, close_idx + 1)
		var after = rest.substr(close_idx + 1)
		if after != "":
			if not after.begins_with(":"):
				return false
			port_str = after.substr(1)
	else:
		var colon_idx = rest.find(":")
		if colon_idx >= 0:
			if rest.find(":", colon_idx + 1) >= 0:
				return false
			host = rest.substr(0, colon_idx)
			port_str = rest.substr(colon_idx + 1)
	if not (host in ["127.0.0.1", "localhost", "[::1]"]):
		return false
	if port_str != "":
		for i in range(port_str.length()):
			var code = port_str.ord_at(i)
			if code < 48 or code > 57:
				return false
		var p = int(port_str)
		if p < 1 or p > 65535:
			return false
	return true

func _ws_send_frame(id, opcode, payload_bytes):
	if not _ws_conns.has(id):
		return false
	var conn = _ws_conns[id]
	if conn.state != "open":
		return false
	var plen = payload_bytes.size()
	var frame = PoolByteArray()
	frame.append(0x80 | (opcode & 0x0F))
	if plen <= 125:
		frame.append(plen)
	elif plen <= 65535:
		frame.append(126)
		frame.append((plen >> 8) & 0xFF)
		frame.append(plen & 0xFF)
	else:
		frame.append(127)
		frame.append(0)
		frame.append(0)
		frame.append(0)
		frame.append(0)
		frame.append((plen >> 24) & 0xFF)
		frame.append((plen >> 16) & 0xFF)
		frame.append((plen >> 8) & 0xFF)
		frame.append(plen & 0xFF)
	if plen > 0:
		frame.append_array(payload_bytes)
	var err = conn.stream.put_data(frame)
	if err != OK:
		_ws_drop_conn(id, true)
		return false
	return true

func _ws_drop_conn(id, notify_disconnect = true):
	if not _ws_conns.has(id):
		return
	var conn = _ws_conns[id]
	var was_open = (conn.state == "open")
	_ws_conns.erase(id)
	if conn.stream != null:
		conn.stream.disconnect_from_host()
	if was_open and notify_disconnect:
		_on_client_disconnected(id, false)

func _ws_disconnect_peer(id, code = 1000, reason = "closed", notify_disconnect = true):
	if not _ws_conns.has(id):
		return
	var conn = _ws_conns[id]
	if conn.state == "open":
		var payload = PoolByteArray()
		payload.append((code >> 8) & 0xFF)
		payload.append(code & 0xFF)
		var rbytes = str(reason).to_utf8()
		if rbytes.size() > 0:
			payload.append_array(rbytes)
		_ws_send_frame(id, 0x8, payload)
	_ws_drop_conn(id, notify_disconnect)

func _ws_process_handshake(id, conn):
	var raw_str = conn.buf.get_string_from_utf8()
	var hdr_end = raw_str.find("\r\n\r\n")
	if hdr_end < 0:
		if conn.buf.size() > MAX_WS_HEADER_BYTES:
			var bad_resp = "HTTP/1.1 431 Request Header Fields Too Large\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
			conn.stream.put_data(bad_resp.to_utf8())
			_ws_drop_conn(id, false)
		return false
	var hdr_text = raw_str.substr(0, hdr_end)
	var consumed = raw_str.substr(0, hdr_end + 4).to_utf8().size()
	if consumed >= conn.buf.size():
		conn.buf = PoolByteArray()
	else:
		conn.buf = conn.buf.subarray(consumed, conn.buf.size() - 1)

	var lines = hdr_text.split("\r\n")
	var headers = {}
	for i in range(1, lines.size()):
		var ln = lines[i]
		var sep = ln.find(":")
		if sep < 0:
			continue
		var k = ln.substr(0, sep).strip_edges().to_lower()
		var v = ln.substr(sep + 1).strip_edges()
		headers[k] = v

	var upgrade = str(headers.get("upgrade", "")).to_lower()
	var ws_key = str(headers.get("sec-websocket-key", "")).strip_edges()
	if upgrade.find("websocket") < 0 or ws_key == "":
		var bad = "HTTP/1.1 400 Bad Request\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Length: 11\r\nConnection: close\r\n\r\nBad Request"
		conn.stream.put_data(bad.to_utf8())
		_ws_drop_conn(id, false)
		return false

	var origin = str(headers.get("origin", ""))
	if not _is_allowed_origin(origin):
		_log("Rejected WebSocket upgrade from forbidden Origin: %s" % origin)
		var forb = "HTTP/1.1 403 Forbidden\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Length: 16\r\nConnection: close\r\n\r\nForbidden Origin"
		conn.stream.put_data(forb.to_utf8())
		_ws_drop_conn(id, false)
		return false

	var ctx = HashingContext.new()
	ctx.start(HashingContext.HASH_SHA1)
	ctx.update((ws_key + WS_GUID).to_utf8())
	var accept = Marshalls.raw_to_base64(ctx.finish())
	var resp = "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: %s\r\n\r\n" % accept
	var err = conn.stream.put_data(resp.to_utf8())
	if err != OK:
		_ws_drop_conn(id, false)
		return false
	conn.state = "open"
	_on_client_connected(id, "")
	return true

func _ws_process_frames(id, conn):
	while _ws_conns.has(id) and conn.state == "open":
		var bsize = conn.buf.size()
		if bsize < 2:
			return
		var b0 = conn.buf[0]
		var b1 = conn.buf[1]
		var fin = (b0 & 0x80) != 0
		var opcode = b0 & 0x0F
		var masked = (b1 & 0x80) != 0
		var plen = b1 & 0x7F
		var pos = 2
		if plen == 126:
			if bsize < 4:
				return
			plen = (conn.buf[2] << 8) | conn.buf[3]
			pos = 4
		elif plen == 127:
			if bsize < 10:
				return
			if conn.buf[2] != 0 or conn.buf[3] != 0 or conn.buf[4] != 0 or conn.buf[5] != 0:
				_ws_disconnect_peer(id, 1009, "message_too_big", true)
				return
			plen = (conn.buf[6] << 24) | (conn.buf[7] << 16) | (conn.buf[8] << 8) | conn.buf[9]
			pos = 10
		if plen < 0 or plen > MAX_WS_MESSAGE_BYTES:
			_ws_disconnect_peer(id, 1009, "message_too_big", true)
			return
		var mask_len = 4 if masked else 0
		if bsize < pos + mask_len + plen:
			return
		var mask_bytes = PoolByteArray()
		if masked:
			mask_bytes = conn.buf.subarray(pos, pos + 3)
			pos += 4
		var payload = PoolByteArray()
		if plen > 0:
			payload = conn.buf.subarray(pos, pos + plen - 1)
			if masked:
				for i in range(plen):
					payload[i] = payload[i] ^ mask_bytes[i & 3]
		var next_pos = pos + plen
		if next_pos >= bsize:
			conn.buf = PoolByteArray()
		else:
			conn.buf = conn.buf.subarray(next_pos, bsize - 1)

		if opcode == 0x8:
			_ws_disconnect_peer(id, 1000, "bye", true)
			return
		elif opcode == 0x9:
			_ws_send_frame(id, 0xA, payload)
		elif opcode == 0xA:
			pass
		elif opcode == 0x1 or opcode == 0x2 or opcode == 0x0:
			if opcode != 0x0:
				conn.frag_opcode = opcode
				conn.frag_buf = PoolByteArray()
			if conn.frag_buf.size() + payload.size() > MAX_WS_MESSAGE_BYTES:
				_ws_disconnect_peer(id, 1009, "message_too_big", true)
				return
			if payload.size() > 0:
				var fbuf = conn["frag_buf"]
				fbuf.append_array(payload)
				conn["frag_buf"] = fbuf
			if fin:
				var msg_bytes = conn["frag_buf"]
				conn["frag_buf"] = PoolByteArray()
				var msg_op = conn["frag_opcode"]
				conn["frag_opcode"] = 0
				if msg_op == 0x1:
					_handle_text_message(id, msg_bytes.get_string_from_utf8())
		else:
			_ws_disconnect_peer(id, 1002, "unsupported_opcode", true)
			return

func _poll_ws_server():
	if _tcp_server == null or not _tcp_server.is_listening():
		return
	while _tcp_server.is_connection_available():
		var stream = _tcp_server.take_connection()
		if stream == null:
			break
		stream.set_no_delay(true)
		var cid = _next_conn_id
		_next_conn_id += 1
		_ws_conns[cid] = {
			"id": cid,
			"stream": stream,
			"state": "handshake",
			"buf": PoolByteArray(),
			"frag_opcode": 0,
			"frag_buf": PoolByteArray(),
			"created_ms": OS.get_ticks_msec()
		}

	var now_ms = OS.get_ticks_msec()
	var ids = _ws_conns.keys()
	for cid in ids:
		if not _ws_conns.has(cid):
			continue
		var conn = _ws_conns[cid]
		var st = conn.stream.get_status()
		if st == StreamPeerTCP.STATUS_NONE or st == StreamPeerTCP.STATUS_ERROR:
			_ws_drop_conn(cid, true)
			continue
		if conn.state == "handshake" and (now_ms - conn.created_ms) > WS_HANDSHAKE_TIMEOUT_MS:
			_ws_drop_conn(cid, false)
			continue
		var avail = conn.stream.get_available_bytes()
		if avail > 0:
			var res = conn.stream.get_partial_data(avail)
			if res[0] != OK:
				_ws_drop_conn(cid, true)
				continue
			var chunk = res[1]
			if typeof(chunk) == TYPE_RAW_ARRAY and chunk.size() > 0:
				var buf = conn["buf"]
				buf.append_array(chunk)
				conn["buf"] = buf
		if conn["state"] == "handshake" and conn["buf"].size() > 0:
			if not _ws_process_handshake(cid, conn):
				continue
		if _ws_conns.has(cid) and conn["state"] == "open" and conn["buf"].size() > 0:
			_ws_process_frames(cid, conn)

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
	if _pending_ack != null and int(_pending_ack.peer_id) == id:
		_pending_ack = null
	if id == _seat_peer_id:
		_seat_peer_id = -1
		_pending_pull_check = 0
		_set_pull_lock(false)
	_peers.erase(id)

func _send_json(id, payload):
	if not _ws_has_peer(id):
		return
	_ws_send_frame(id, 0x1, to_json(payload).to_utf8())

func _handle_text_message(id, text):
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
		"toggle_lang":
			if Global != null:
				Global.is_simplified = not bool(Global.get("is_simplified"))
				_send_json(id, {"type": "lang_toggled", "simplified": bool(Global.get("is_simplified"))})
				_maybe_push_state(true)
			else:
				_send_json(id, {"type": "error", "error": "no_global", "detail": "Global autoload unavailable."})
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
		_send_json(id, {"type": "error", "error": "version_mismatch", "detail": "Expected 0.x"})
		return
	var req_token = str(msg.get("seat_token", ""))
	var seat_active = (_seat_peer_id != -1 and _seat_peer_id != id and _ws_has_peer(_seat_peer_id))
	if req_token != "" and req_token != _seat_token:
		_send_json(id, {"type": "error", "error": "invalid_seat_token", "detail": "seat_token does not match active seat."})
		return
	# Require valid seat_token to take over an active online seat
	if seat_active:
		if req_token == "" or req_token != _seat_token:
			_send_json(id, {"type": "error", "error": "seat_occupied", "detail": "Seat is currently occupied; provide valid seat_token to reconnect."})
			return
		_ws_disconnect_peer(_seat_peer_id, 1000, "taken_over", false)
		_peers.erase(_seat_peer_id)
	elif req_token == "":
		# Rotate token on fresh unauthenticated join after previous disconnect
		_seat_token = _gen_token("tok")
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
		_send_json(id, {"type": "error", "error": "version_mismatch", "detail": "Expected 0.x"})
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

func _handle_get_state(id, msg):
	if not _peers.has(id) or not _peers[id].joined:
		_send_json(id, {"type": "error", "error": "not_joined", "detail": "Join or spectate first."})
		return
	if _peers[id].role == "player" and msg.has("seat_token") and str(msg.get("seat_token", "")) != _seat_token:
		_send_json(id, {"type": "error", "error": "seat_invalid", "detail": "Invalid seat_token."})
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

func _is_ui_fade_playing():
	return UI != null and UI.has_node("AnimationPlayer") and UI.get_node("AnimationPlayer").is_playing()

func _is_ui_whirl_playing():
	return UI != null and UI.has_node("ScreenEffect2/EffectPlayer") and UI.get_node("ScreenEffect2/EffectPlayer").is_playing()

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

	if InputSystem != null and bool(InputSystem.get("is_lock")):
		return {"mode": "transition", "reason": "input_locked", "stale": true}
	if _is_ui_fade_playing() or _is_ui_whirl_playing():
		return {"mode": "transition", "reason": "screen_transition", "stale": true}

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

	if EscMenu != null and EscMenu.is_menu_animating():
		return {"mode": "transition", "reason": "esc_menu_animating", "stale": true}
	if Global != null and bool(Global.get("is_game_pause")):
		return {"mode": "transition", "reason": "game_paused", "stale": true}

	if Typewriter != null and Typewriter.is_running():
		if Typewriter.wait_for_accept:
			return {"mode": "dialogue_wait", "reason": "", "stale": false}
		return {"mode": "dialogue_typing", "reason": "typewriter_running", "stale": true}

	var gmap = Global.game_map if Global != null else null
	if gmap != null and is_instance_valid(gmap):
		var player = gmap.player
		if player != null and is_instance_valid(player) and Global.get_game_condition("被巨人抓住中"):
			if player.isCooldowning():
				return {"mode": "transition", "reason": "player_busy", "stale": true}
			return {"mode": "map_explore", "reason": "", "stale": false, "restricted": "grabbed"}
		if gmap.is_any_event_running():
			if _event_running_frames >= 4:
				return {"mode": "cutscene", "reason": "event_running", "stale": true}
			return {"mode": "transition", "reason": "event_check", "stale": true}
		if Global.get_game_condition("安度藥水教學中"):
			return {"mode": "tutorial_ctrl_z", "reason": "", "stale": false}
		if Global.get_game_condition("四目頭盔教學中") and not Global.get_game_condition("頭盔他分裂"):
			return {"mode": "tutorial_split", "reason": "", "stale": false}
		if player != null and is_instance_valid(player):
			if Global.get_game_condition("落下中"):
				if player.isCooldowning():
					return {"mode": "transition", "reason": "player_busy", "stale": true}
				return {"mode": "map_explore", "reason": "", "stale": false, "restricted": "falling"}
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
		if Global != null and bool(Global.get("has_ts_mode")):
			actions.append({"action": "toggle_lang", "label": "切换简繁", "desc": "触发 ui_translate (X) 即时切换简体/繁体中文。", "params": {}})
		return actions
	if mode == "title_settings" or mode == "title_leave" or mode == "esc_menu" or mode == "esc_exit_dialog":
		actions.append({"action": "up", "label": "向上", "desc": "向上移动菜单光标。", "params": {}})
		actions.append({"action": "down", "label": "向下", "desc": "向下移动菜单光标。", "params": {}})
		actions.append({"action": "accept", "label": "确认", "desc": "确认当前选项。", "params": {}})
		actions.append({"action": "cancel", "label": "返回", "desc": "关闭或返回上一级菜单。", "params": {}})
		if Global != null and bool(Global.get("has_ts_mode")) and (mode == "title_settings" or mode == "esc_menu"):
			actions.append({"action": "toggle_lang", "label": "切换简繁", "desc": "触发 ui_translate (X) 即时切换简体/繁体中文。", "params": {}})
		return actions
	if mode == "esc_hint_wait":
		actions.append({"action": "accept", "label": "确认提示", "desc": "确认提示末尾 ▼，返回暂停菜单。", "params": {}})
		return actions
	if mode == "dialogue_wait":
		actions.append({"action": "accept", "label": "继续对话", "desc": "确认 ▼ 并推进当前对白。", "params": {}})
		return actions
	if mode == "tutorial_ctrl_z":
		actions.append({"action": "undo", "label": "回溯", "desc": "按下 Ctrl+Z 触发安度药水教学。", "params": {}})
		actions.append({"action": "wait", "label": "等待", "desc": "保持原地等待状态更新。", "params": {}})
		return actions
	if mode == "tutorial_split":
		actions.append({"action": "split", "label": "拆字", "desc": "按下 Tab 触发四目头盔教学。", "params": {}})
		actions.append({"action": "wait", "label": "等待", "desc": "保持原地等待状态更新。", "params": {}})
		return actions
	if mode == "map_explore":
		var restricted = str(mode_info.get("restricted", ""))
		if restricted == "grabbed" or restricted == "falling":
			var mv_label = "挣扎" if restricted == "grabbed" else "转身"
			var mv_desc = "被巨人抓住中，输入方向挣扎。" if restricted == "grabbed" else "落下中，仅可改变朝向。"
			actions.append({"action": "move", "label": mv_label, "desc": mv_desc, "params": {
				"direction": {"type": "enum", "values": ["up", "down", "left", "right"]}
			}})
			if Global.player_status.get("has_backspace_power", false):
				actions.append({"action": "backspace", "label": "删字", "desc": "尝试挥剑删字。", "params": {}})
			actions.append({"action": "wait", "label": "等待", "desc": "保持原地等待状态更新。", "params": {}})
			return actions
		actions.append({"action": "move", "label": "转身或移动", "desc": "向指定方向转身或前进一步；若与当前 facing 不同，本次仅原地转身不位移（批量移动请多算 1 步）。", "params": {
			"direction": {"type": "enum", "values": ["up", "down", "left", "right"]},
			"dash": {"type": "bool", "optional": true, "desc": "可选：是否按住 ui_shift 跑步/冲刺（移速翻倍）。"}
		}})
		actions.append({"action": "accept", "label": "交互", "desc": "与紧邻面前 1 格（self.facing_char）的文字或物体交互；不可隔着空位「＿」触发。", "params": {}})
		if Global.player_status.get("has_backspace_power", false):
			actions.append({"action": "backspace", "label": "删字", "desc": "使用杜尔之剑删除紧邻面前 1 格（self.facing_char）的文字；不可隔空删除。", "params": {}})
		if Global.player_status.get("has_push_power", false):
			if _pull_locked:
				actions.append({"action": "pull_unlock", "label": "松开拉字", "desc": "释放 ui_alt，结束拉字锁定。", "params": {}})
			else:
				actions.append({"action": "pull_lock", "label": "锁定拉字", "desc": "持续按住 ui_alt，锁定紧邻面前 1 格可拉动的文字（不可隔空）；随后可分步 move 拉动，完成后 pull_unlock。", "params": {}})
		if Global.player_status.get("has_split_power", false):
			actions.append({"action": "split", "label": "拆字", "desc": "使用四目头盔拆分文字（Tab）。", "params": {}})
		if Global.player_status.get("has_ctrl_z_power", false):
			actions.append({"action": "undo", "label": "回溯", "desc": "使用安度药水重置当前动作（Ctrl+Z）。", "params": {}})
		actions.append({"action": "save", "label": "手动存档", "desc": "按下 Ctrl+S 触发手动存档。", "params": {}})
		if Global != null and bool(Global.get("has_ts_mode")):
			actions.append({"action": "toggle_lang", "label": "切换简繁", "desc": "触发 ui_translate (X) 即时切换简体/繁体中文。", "params": {}})
		actions.append({"action": "menu", "label": "打开菜单", "desc": "打开 Esc 暂停与提示菜单。", "params": {}})
		actions.append({"action": "wait", "label": "等待", "desc": "保持原地等待状态更新。", "params": {}})
		return actions
	if mode == "dialogue_typing":
		actions.append({"action": "skip_dialogue", "label": "快进对白", "desc": "按住 ui_skip 快进/跳过当前打字机对白。", "params": {}})
		actions.append({"action": "wait", "label": "等待", "desc": "保持等待对白显示完成。", "params": {}})
		return actions
	# Transition / typing / cutscene
	actions.append({"action": "wait", "label": "等待", "desc": "当前正在演出或过渡中，请等待完成。", "params": {}})
	return actions

func _visible_text(node, raw_text):
	var txt = str(raw_text) if raw_text != null else ""
	if txt == "" or Global == null or not bool(Global.get("is_simplified")):
		return txt
	if node != null and is_instance_valid(node):
		var st = node.get("simplified_text")
		if st != null and str(st) != "":
			return str(st)
	if Global.has_method("t_to_s"):
		return str(Global.t_to_s(txt))
	return txt

func _color_hex(c):
	if typeof(c) != TYPE_COLOR:
		return "#ffffff"
	return "#%02x%02x%02x" % [int(round(c.r * 255.0)), int(round(c.g * 255.0)), int(round(c.b * 255.0))]

func _is_occluded(occluders, wx_px, wy_px, target_z):
	var pt = Vector2(wx_px, wy_px)
	for occ in occluders:
		if occ.z >= target_z and occ.rect.has_point(pt):
			return true
	return false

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
		var use_sc_ui = (Global != null and bool(Global.get("is_simplified")))
		if mode_info.mode == "title_leave":
			var leave_idx = 0
			if cur.has_node("Leave/指標"):
				leave_idx = 0 if cur.get_node("Leave/指標").position.y < 570.0 else 1
			world["ui"] = {
				"kind": "title_leave",
				"options": ["我还不太确定", "确定要离开"] if use_sc_ui else ["我還不太確定", "確定要離開"],
				"selected_index": leave_idx
			}
			return world
		if mode_info.mode == "title_settings":
			var gs = Global.get("settings") if Global != null and typeof(Global.get("settings")) == TYPE_DICTIONARY else {}
			var se_lv = int(clamp(int(gs.get("se_level", 2)), 0, 3))
			var bgm_lv = int(clamp(int(gs.get("bgm_level", 2)), 0, 3))
			var light_lv = int(clamp(int(gs.get("light_level", 1)), 0, 2))
			var ts_on = int(clamp(int(gs.get("has_ts_mode", 0)), 0, 1))
			var vol_labels = ["無", "弱", "中", "強"]
			var light_labels = ["暗", "中", "亮"]
			var ts_labels = ["關閉", "開啟"]
			var raw_sidx = int(cur.get("now_setting_index")) if cur.get("now_setting_index") != null else 4
			var hide_ts = bool(Global.get("is_steam_lang_zh")) if Global != null else false
			var s_opts = [
				_visible_text(null, "音效：%s" % vol_labels[se_lv]),
				_visible_text(null, "音樂：%s" % vol_labels[bgm_lv]),
				_visible_text(null, "亮度：%s" % light_labels[light_lv])
			]
			var mapped_sidx = raw_sidx
			if not hide_ts:
				s_opts.append(_visible_text(null, "簡繁切換：%s" % ts_labels[ts_on]))
				s_opts.append(_visible_text(null, "返回"))
			else:
				s_opts.append(_visible_text(null, "返回"))
				if raw_sidx >= 4:
					mapped_sidx = 3
			world["ui"] = {
				"kind": "title_settings",
				"options": s_opts,
				"selected_index": int(clamp(mapped_sidx, 0, s_opts.size() - 1)),
				"setting_index": raw_sidx,
				"settings": {
					"se_level": se_lv,
					"bgm_level": bgm_lv,
					"light_level": light_lv,
					"simplified": use_sc_ui
				}
			}
			return world
		var has_save = cur.has_save_file()
		var opts = ["開始冒險", "繼續冒險", "調整設定", "願望清單"] if has_save else ["開始冒險", "調整設定", "願望清單"]
		if Global.no_steam and opts.size() > 0 and opts[opts.size() - 1] == "願望清單":
			opts.pop_back()
		for oi in range(opts.size()):
			opts[oi] = _visible_text(null, opts[oi])
		world["ui"] = {
			"kind": mode_info.mode,
			"options": opts,
			"selected_index": int(cur.get("now_option_index")) if cur.get("now_option_index") != null else 0
		}
		return world

	if EscMenu != null and EscMenu.is_open:
		var use_sc_esc = (Global != null and bool(Global.get("is_simplified")))
		if mode_info.mode == "esc_exit_dialog":
			world["ui"] = {
				"kind": "esc_exit_dialog",
				"selected_index": int(EscMenu.now_exit_index),
				"options": ["我还不太确定", "确定要离开"] if use_sc_esc else ["我還不太確定", "確定要離開"]
			}
			return world
		var hint_nodes = []
		if EscMenu.has_node("Container/提示"):
			var ht = ""
			for ch in EscMenu.get_node("Container/提示").get_children():
				if ch.get("text") != null:
					ht += _visible_text(ch, ch.get("text"))
			if ht != "":
				hint_nodes.append(ht)
		var ctrl_hints = []
		if Global.player_status.get("has_backspace_power", false):
			ctrl_hints.append(_visible_text(null, "刪字(backspace)"))
		if Global.player_status.get("has_push_power", false):
			ctrl_hints.append(_visible_text(null, "推字/組字(move)" if Global.player_status.get("has_split_power", false) else "推字(move)"))
			ctrl_hints.append(_visible_text(null, "拉字(pull_lock+move)"))
		if Global.player_status.get("has_split_power", false):
			ctrl_hints.append(_visible_text(null, "拆字(split)"))
		if Global.player_status.get("has_ctrl_z_power", false):
			ctrl_hints.append(_visible_text(null, "重置/回溯(undo)"))
		var hint_opt = _visible_text(null, "想找個提示")
		if EscMenu.has_node("Container/想找個提示/WordSprite"):
			var hws = EscMenu.get_node("Container/想找個提示/WordSprite")
			var hws_txt = _visible_text(hws, hws.get("text"))
			if hws_txt != "":
				hint_opt = hws_txt
		world["ui"] = {
			"kind": mode_info.mode,
			"murmur": _visible_text(null, EscMenu.murmur_text),
			"revealed_hints": hint_nodes,
			"controls_hint": ctrl_hints,
			"selected_index": int(EscMenu.now_select_index),
			"options": [hint_opt, _visible_text(null, "繼續冒險"), _visible_text(null, "離開遊戲")]
		}
		return world

	var gmap = Global.game_map if Global != null else null
	if gmap != null and is_instance_valid(gmap):
		world["map_name"] = str(Global.now_map_name)
		world["section_name"] = str(Global.now_game_section) if Global.now_game_section != null else ""

		# Full-screen ending VideoPlayer covers the entire 1920x1080 map: omit occluded grid_rows for Information Parity & token savings
		if gmap.has_node("VideoPlayer"):
			var vpl = gmap.get_node("VideoPlayer")
			if vpl.visible and vpl.is_playing():
				var vpos = float(vpl.stream_position)
				world["ending_video_playing"] = true
				world["ending_video_time"] = stepify(vpos, 0.5)
				var use_sc = (Global != null and bool(Global.get("is_simplified")))
				var cue_idx = -1
				var cue_text = ""
				for ci in range(ENDING_VIDEO_CUES.size()):
					var c = ENDING_VIDEO_CUES[ci]
					if vpos >= float(c["t"]) and vpos <= float(c["end"]):
						cue_idx = ci
						cue_text = str(c["sc"]) if use_sc else str(c["tc"])
						break
				world["ending_video_cue_index"] = cue_idx
				if cue_text != "":
					world["ending_video_caption"] = cue_text
					world["dialogue_text"] = cue_text
				if gmap.player != null and is_instance_valid(gmap.player):
					for pc in gmap.player.get_children():
						if str(pc.name).begins_with("Backspace_fail") or str(pc.name).find("Backspace_fail") >= 0:
							world["backspace_failed"] = true
							break
				var ev_shaking = false
				if gmap.player != null and is_instance_valid(gmap.player) and gmap.player.has_node("Camera"):
					var cam_ev = gmap.player.get_node("Camera")
					var tsf_ev = cam_ev.get("total_shake_frame")
					var nsf_ev = cam_ev.get("now_shake_frame")
					if tsf_ev != null and float(tsf_ev) > 0.0 and (nsf_ev == null or float(nsf_ev) <= float(tsf_ev)):
						ev_shaking = true
				if UI != null and UI.has_node("ShakeEffect") and UI.get_node("ShakeEffect").visible:
					ev_shaking = true
				if ev_shaking:
					world["screen_shake"] = true
				if _is_ui_fade_playing():
					world["screen_fade"] = true
				if Sound != null and Sound.get("BGM") != null and is_instance_valid(Sound.BGM) and Sound.BGM.playing and str(Sound.get("current_bgm_path")) != "":
					world["bgm"] = str(Sound.current_bgm_path).get_file().get_basename()
				return world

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

		# Collect active black ProxyTexture occluders (e.g. 遮 / 遮牆 / 遮2 / 遮3 hiding unrevealed dark areas)
		var occluders = []
		for oev in get_tree().get_nodes_in_group("events"):
			if not is_instance_valid(oev) or not oev.existing or not oev.is_visible_in_tree():
				continue
			if oev.modulate.a < 0.5 or str(oev.text) != "":
				continue
			for och in oev.get_children():
				if och is Sprite and och.is_visible_in_tree() and och.modulate.a >= 0.5 and och.texture is ProxyTexture:
					var tsz = och.texture.get_size()
					var rw = (tsz.x if tsz.x > 0 else 1.0) * abs(och.scale.x)
					var rh = (tsz.y if tsz.y > 0 else 1.0) * abs(och.scale.y)
					if rw >= 30.0 and rh >= 30.0:
						var orig = och.global_position - (Vector2(rw, rh) * 0.5 if och.centered else Vector2.ZERO)
						occluders.append({"rect": Rect2(orig, Vector2(rw, rh)), "z": int(oev.z_index)})

		# Pass 0: Static PNG background character layer (for maps with pre-rendered text-art sprites)
		var bg_key = str(Global.now_map_name)
		if STATIC_BG_GRIDS.has(bg_key):
			var bg_rows = STATIC_BG_GRIDS[bg_key]
			for gy in range(vp_h):
				var wy = vp_y + gy
				if wy >= 0 and wy < bg_rows.size():
					var brow = bg_rows[wy]
					for gx in range(vp_w):
						var wx = vp_x + gx
						if wx >= 0 and wx < brow.length():
							var bch = brow.substr(wx, 1)
							if bch != "＿" and not _is_occluded(occluders, (wx + 0.5) * cell_w, (wy + 0.5) * cell_h, 0):
								grid_arr[gy][gx] = _visible_text(null, bch)

		# Visual-only annotations: standalone decorative WordSprites (buildings/signs/trees) + interactive events + TopLayer fixed text
		# STRICTLY DO NOT read gmap.sentence_rules or unrevealed event commands/conditions!
		var styled = []
		var glowing = []
		var active_anims = []
		var top_layer = gmap.get_node("TopLayer") if gmap.has_node("TopLayer") else null

		# Pass 1: Standalone decorative & animated WordSprites (e.g. 鐵舖/食堂/樹, falling-dialog*) not owned by Event nodes
		for ws in get_tree().get_nodes_in_group("word_sprite"):
			if not is_instance_valid(ws) or not ws.is_visible_in_tree():
				continue
			if ws.modulate.a <= 0.01:
				continue
			if not gmap.is_a_parent_of(ws):
				continue
			var par = ws.get_parent()
			if par != null and par.is_in_group("events") and ws.name == "WordSprite":
				continue
			if par != null and par is CanvasItem and par.modulate.a <= 0.01:
				continue
			if top_layer != null and top_layer.is_a_parent_of(ws):
				continue
			var wtxt = _visible_text(ws, ws.get("text"))
			if wtxt == "":
				continue
			var wpos = gmap.world_to_map(ws.global_position)
			var base_wx = int(wpos.x)
			var base_wy = int(wpos.y)
			var wly = base_wy - vp_y
			if wly < 0 or wly >= vp_h:
				continue
			var wcol = _color_hex(ws.get("text_color")) if ws.get("text_color") != null else "#ffffff"
			for ci in range(wtxt.length()):
				var ch = wtxt.substr(ci, 1)
				if ch == "＿" or ch == " " or ch == "　":
					continue
				var cwx = base_wx + ci
				var wlx = cwx - vp_x
				if wlx < 0 or wlx >= vp_w:
					continue
				if _is_occluded(occluders, (cwx + 0.5) * cell_w, (base_wy + 0.5) * cell_h, int(ws.z_index)):
					continue
				grid_arr[wly][wlx] = ch
				if wcol != "#ffffff":
					styled.append({
						"x": cwx,
						"y": base_wy,
						"char": ch,
						"color": wcol,
						"rotation": 0,
						"typed": false,
						"dialog_end": false
					})

		# Pass 2: Interactive map events (NPCs, doors, pushable/deletable words, typed dialogue)
		var top_off_x = int(round(top_layer.offset.x / cell_w)) if top_layer != null else 0
		var top_off_y = int(round(top_layer.offset.y / cell_h)) if top_layer != null else 0
		var typed_rows = {}
		var helmet_overlays = []
		var moving_entities = []
		var dmap_e = {2: "down", 4: "left", 6: "right", 8: "up"}
		for ev in get_tree().get_nodes_in_group("events"):
			if not is_instance_valid(ev) or not ev.existing or not ev.is_visible_in_tree():
				continue
			if ev.modulate.a <= 0.01:
				continue
			var is_top = (top_layer != null and top_layer.is_a_parent_of(ev))
			var is_typed = ev.is_in_group("typed")
			var is_end = ev.is_in_group("dialog-end-icon")
			var pos = ev.nowPos
			var lx = (int(pos.x) + top_off_x) if is_top else (int(pos.x) - vp_x)
			var ly = (int(pos.y) + top_off_y) if is_top else (int(pos.y) - vp_y)
			if ly < 0 or ly >= vp_h or lx < 0 or lx >= vp_w:
				continue
			if not is_top and not is_typed and not is_end:
				if _is_occluded(occluders, (int(pos.x) + 0.5) * cell_w, (int(pos.y) + 0.5) * cell_h, int(ev.z_index)):
					continue
			var ev_disp_node = ev
			if ev.has_node("WordSprite") and (ev.get("simplified_text") == null or str(ev.get("simplified_text")) == ""):
				ev_disp_node = ev.get_node("WordSprite")
			var ev_disp = _visible_text(ev_disp_node, ev.text)
			if ev_disp != "":
				grid_arr[ly][lx] = ev_disp
			var col = "#ffffff"
			var eff_alpha = float(ev.modulate.a)
			if ev.has_node("WordSprite"):
				var ews = ev.get_node("WordSprite")
				eff_alpha *= float(ews.modulate.a)
				if ews.get("text_color") != null:
					col = _color_hex(ews.get("text_color"))
			var rot = int(ev.get("center_rotation")) if ev.get("center_rotation") != null else 0
			var is_glowing = false
			if ev.has_node("loop_light") and ev.get_node("loop_light").is_visible_in_tree():
				is_glowing = true
			elif ev.has_node("LoopLight") and ev.get_node("LoopLight").is_visible_in_tree():
				is_glowing = true
			var is_translucent = (eff_alpha > 0.01 and eff_alpha < 0.95)
			var anim_tag = ""
			if bool(ev.get("has_sprite_animation")) and ev.has_node("WordSprite"):
				var awst = ev.get_node("WordSprite").texture
				if awst != null and awst.resource_path != "":
					anim_tag = awst.resource_path.get_file().get_basename()
				else:
					anim_tag = "sprite_animation"
			elif ev.has_node("Helmet"):
				var hnode = ev.get_node("Helmet")
				if is_instance_valid(hnode) and hnode.is_visible_in_tree():
					var htex = hnode.get("texture")
					var hpath = str(htex.resource_path) if htex != null else ""
					var hframe = int(hnode.get("frame")) if hnode.get("frame") != null else 0
					if hpath.find("helmet_unzip") >= 0:
						anim_tag = "helmet_unzip"
						if hframe >= 18:
							grid_arr[ly][lx] = "人"
							helmet_overlays.append({"lx": lx, "ly": ly, "char": "人"})
							if ly + 1 < vp_h:
								grid_arr[ly + 1][lx] = "也"
								helmet_overlays.append({"lx": lx, "ly": ly + 1, "char": "也"})
						else:
							grid_arr[ly][lx] = "他"
					elif hpath.find("helmet_zip") >= 0:
						anim_tag = "helmet_zip"
						if hframe >= 24:
							grid_arr[ly][lx] = "他"
							helmet_overlays.append({"lx": lx, "ly": ly, "char": "他"})
						else:
							grid_arr[ly][lx] = "人"
							if ly + 1 < vp_h:
								grid_arr[ly + 1][lx] = "也"
					else:
						anim_tag = "helmet_zip"
			if is_typed and ev_disp != "" and not is_end:
				if not typed_rows.has(ly):
					typed_rows[ly] = {}
				typed_rows[ly][lx] = ev_disp
			if col != "#ffffff" or rot != 0 or is_typed or is_end or is_glowing or is_translucent or anim_tag != "":
				var cell_ch = ev_disp if ev_disp != "" else str(grid_arr[ly][lx])
				var cell_meta = {
					"x": vp_x + lx,
					"y": vp_y + ly,
					"char": cell_ch,
					"color": col,
					"rotation": rot,
					"typed": is_typed,
					"dialog_end": is_end
				}
				if is_glowing:
					cell_meta["glow"] = true
					glowing.append({"x": vp_x + lx, "y": vp_y + ly, "char": cell_ch})
				if is_translucent:
					cell_meta["opacity"] = stepify(eff_alpha, 0.05)
				if anim_tag != "":
					cell_meta["sprite_anim"] = anim_tag
					active_anims.append({"x": vp_x + lx, "y": vp_y + ly, "char": cell_ch, "anim": anim_tag})
				styled.append(cell_meta)
			# Dynamic child WordSprite nodes attached to events (e.g. jail guard floating speech)
			for ec in ev.get_children():
				if not is_instance_valid(ec) or ec.name == "WordSprite" or not (ec is Node2D) or not ec.is_visible_in_tree():
					continue
				if ec.get("text") != null and str(ec.get("text")) != "":
					var cwx = int(round((ev.position.x + ec.position.x - cell_w * 0.5) / cell_w))
					var cwy = int(round((ev.position.y + ec.position.y - cell_h * 0.5) / cell_h))
					var clx = cwx - vp_x
					var cly = cwy - vp_y
					if cly >= 0 and cly < vp_h and clx >= 0 and clx < vp_w:
						grid_arr[cly][clx] = _visible_text(ec, ec.get("text"))
			# Moving NPC / enemy facing & state
			if not is_typed and not is_end and ev_disp != "" and (ev.isMoving() or (ev.get("move_speed") != null and int(ev.get("move_speed")) > 0 and ev.get("loop_move_route") != null and str(ev.get("loop_move_route")) != "")):
				moving_entities.append({
					"x": vp_x + lx,
					"y": vp_y + ly,
					"char": ev_disp,
					"facing": dmap_e.get(int(ev.direction), "down"),
					"moving": bool(ev.isMoving())
				})

		# Pass 2.5: Visible end-credit QR code sprite (prevents invisible wall confusion)
		var cur_root = get_tree().current_scene
		if cur_root != null:
			for qr_name in ["qq_qrcode2", "qq_qrcode"]:
				if cur_root.has_node(qr_name):
					var qr = cur_root.get_node(qr_name)
					if qr is Sprite and qr.is_visible_in_tree() and qr.modulate.a > 0.01 and qr.texture != null:
						if qr.material is ShaderMaterial:
							var qt = qr.material.get_shader_param("time")
							if qt != null and float(qt) <= 0.05:
								continue
						var tex_sz = qr.texture.get_size() * qr.scale
						var tl = qr.global_position + qr.offset * qr.scale
						if qr.centered:
							tl -= tex_sz * 0.5
						var qx0 = int(floor(tl.x / cell_w))
						var qy0 = int(floor(tl.y / cell_h))
						var qw = int(max(1, round(tex_sz.x / cell_w)))
						var qh = int(max(1, round(tex_sz.y / cell_h)))
						for qy in range(qy0, qy0 + qh):
							var qly = qy - vp_y
							if qly < 0 or qly >= vp_h:
								continue
							for qx in range(qx0, qx0 + qw):
								var qlx = qx - vp_x
								if qlx < 0 or qlx >= vp_w:
									continue
								grid_arr[qly][qlx] = "■"
						var qr_short = _visible_text(null, "二維碼")
						if qw >= 3:
							var mid_ly = qy0 + int(qh / 2) - vp_y
							var start_lx = qx0 + int((qw - qr_short.length()) / 2) - vp_x
							if mid_ly >= 0 and mid_ly < vp_h:
								for qci in range(qr_short.length()):
									var qlxc = start_lx + qci
									if qlxc >= 0 and qlxc < vp_w:
										grid_arr[mid_ly][qlxc] = qr_short.substr(qci, 1)
						world["qr_code_rect"] = {
							"x": qx0,
							"y": qy0,
							"w": qw,
							"h": qh,
							"label": _visible_text(null, "QQ群二維碼")
						}
						break

		# Pass 3: Player (render only when visible to human; align animated offset if diverged from nowPos)
		if gmap.player != null and is_instance_valid(gmap.player):
			var pl = gmap.player
			var p_vis = pl.is_visible_in_tree() and pl.modulate.a > 0.01
			if p_vis:
				var has_sp = pl.has_node("Sprite")
				var has_ws = pl.has_node("WordSprite")
				if has_sp or has_ws:
					var sp_vis = has_sp and pl.get_node("Sprite").is_visible_in_tree() and pl.get_node("Sprite").modulate.a > 0.01
					var ws_vis = has_ws and pl.get_node("WordSprite").is_visible_in_tree() and pl.get_node("WordSprite").modulate.a > 0.01
					if not sp_vis and not ws_vis:
						p_vis = false
			if p_vis:
				var p_cell = pl.nowPos
				if pl.position.distance_to(Vector2(pl.nowPos.x * cell_w, pl.nowPos.y * cell_h)) > cell_w * 1.1:
					p_cell = Vector2(int(round(pl.position.x / cell_w)), int(round(pl.position.y / cell_h)))
				if vp_rect.has_point(p_cell):
					var plx = int(p_cell.x) - vp_x
					var ply = int(p_cell.y) - vp_y
					if ply >= 0 and ply < vp_h and plx >= 0 and plx < vp_w:
						var pch = "我"
						if pl.has_node("WordSprite"):
							var pws = pl.get_node("WordSprite")
							if pws.is_visible_in_tree() and str(pws.text) != "":
								pch = _visible_text(pws, pws.text)
						grid_arr[ply][plx] = pch

		var rows = []
		for r in grid_arr:
			var line = ""
			for ch in r:
				line += str(ch)
			rows.append(line)
		world["grid_rows"] = rows
		world["grid_size"] = {"width": vp_w, "height": vp_h}
		world["viewport"] = {"x": vp_x, "y": vp_y, "width": vp_w, "height": vp_h}
		world["map_bounds"] = {"x": bx, "y": by, "width": bw, "height": bh}
		if typed_rows.size() > 0:
			for ho in helmet_overlays:
				var hly = int(ho["ly"])
				var hlx = int(ho["lx"])
				if typed_rows.has(hly) and not typed_rows[hly].has(hlx):
					typed_rows[hly][hlx] = str(ho["char"])
			var ys = typed_rows.keys()
			ys.sort()
			var dlines = []
			for ty in ys:
				var xs = typed_rows[ty].keys()
				xs.sort()
				var dline = ""
				for tx in xs:
					dline += typed_rows[ty][tx]
				if dline != "":
					dlines.append(dline)
			if dlines.size() > 0:
				world["dialogue_text"] = PoolStringArray(dlines).join("\n")
		if styled.size() > 0:
			world["styled_cells"] = styled
		if glowing.size() > 0:
			world["glowing_cells"] = glowing
		if active_anims.size() > 0:
			world["sprite_animations"] = active_anims
		if moving_entities.size() > 0:
			world["moving_entities"] = moving_entities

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

		var legal_playing = gmap.has_played_sentence_legal_animation()
		world["sentence_legal_playing"] = legal_playing
		if legal_playing and gmap.has_node("SentenceLegal"):
			var sl = gmap.get_node("SentenceLegal")
			var sx = int(round(sl.position.x / cell_w))
			var sy = int(round(sl.position.y / cell_h))
			var sw = 1
			var sh = 1
			if sl.has_node("r"):
				sw = int(max(1, round(sl.get_node("r").position.x / cell_w)))
			if sl.has_node("b"):
				sh = int(max(1, round(sl.get_node("b").position.y / cell_h)))
			var legal_chars = ""
			for ry in range(sy, sy + sh):
				var lry = ry - vp_y
				if lry >= 0 and lry < vp_h:
					for rx in range(sx, sx + sw):
						var lrx = rx - vp_x
						if lrx >= 0 and lrx < vp_w:
							var lch = str(grid_arr[lry][lrx])
							if lch != "＿" and lch != " ":
								legal_chars += lch
			world["sentence_legal_rect"] = {"x": sx, "y": sy, "w": sw, "h": sh, "text": legal_chars}
		world["dialogue_waiting"] = (Typewriter != null and Typewriter.is_running() and Typewriter.wait_for_accept)

		var shaking = false
		if gmap.player != null and is_instance_valid(gmap.player) and gmap.player.has_node("Camera"):
			var cam_s = gmap.player.get_node("Camera")
			var tsf = cam_s.get("total_shake_frame")
			var nsf = cam_s.get("now_shake_frame")
			if tsf != null and float(tsf) > 0.0 and (nsf == null or float(nsf) <= float(tsf)):
				shaking = true
		if UI != null and UI.has_node("ShakeEffect") and UI.get_node("ShakeEffect").visible:
			shaking = true
		if shaking:
			world["screen_shake"] = true
		if UI != null and bool(UI.get("is_esc_hint_active")):
			world["esc_hint_visible"] = true

		# Backspace fail animation detection (latched during settle window + live child check)
		if _saw_backspace_fail:
			world["backspace_failed"] = true
		elif gmap.player != null and is_instance_valid(gmap.player):
			for pc in gmap.player.get_children():
				if str(pc.name).begins_with("Backspace_fail") or str(pc.name).find("Backspace_fail") >= 0:
					world["backspace_failed"] = true
					break

		# Story text highlight animation (MainMap.play_text_highlight_animation -> Light.tscn children)
		var hl_cells = []
		var hl_chars = ""
		for mc in gmap.get_children():
			if not is_instance_valid(mc) or not (mc is Node2D) or not mc.is_visible_in_tree():
				continue
			var mn_lo = str(mc.name).to_lower()
			if mn_lo == "light" or mn_lo.begins_with("@light@"):
				var hlx = int(floor(mc.position.x / cell_w))
				var hly = int(floor(mc.position.y / cell_h))
				var lhx = hlx - vp_x
				var lhy = hly - vp_y
				if lhy >= 0 and lhy < vp_h and lhx >= 0 and lhx < vp_w:
					hl_cells.append({"x": hlx, "y": hly})
					var hch = str(grid_arr[lhy][lhx])
					if hch != "＿" and hch != " ":
						hl_chars += hch
		if hl_cells.size() > 0:
			world["highlight_cells"] = hl_cells
			if hl_chars != "":
				world["highlight_text"] = hl_chars

		# Falling background, eye opening, dark vignette, ground type & save hint
		if gmap.has_node("falling") and gmap.get_node("falling").visible:
			world["falling_animation"] = true
			world["scene_effect"] = "falling_shaft"
			world["scene_effect_desc"] = "两侧岩窟壁高速向上滚动，玩家悬空坠落中"
		if gmap.has_node("slime_cave_eye") and gmap.get_node("slime_cave_eye").visible:
			world["eye_opening"] = true
			if not world.has("scene_effect"):
				world["scene_effect"] = "eye_opening"
				world["scene_effect_desc"] = "黑暗中缓缓睁开双眼"
		if gmap.has_node("Dark/Sprite") and gmap.get_node("Dark/Sprite").is_visible_in_tree():
			world["dark_vignette"] = true
		var wtype = str(gmap.get("walk_type")) if gmap.get("walk_type") != null else ""
		if wtype != "":
			world["ground_type"] = wtype
		if UI != null and UI.has_node("上下橫條/提示區/存檔提示/AnimationPlayer"):
			if UI.get_node("上下橫條/提示區/存檔提示/AnimationPlayer").is_playing():
				world["save_hint_visible"] = true
		if _is_ui_fade_playing():
			world["screen_fade"] = true
		if _is_ui_whirl_playing():
			world["screen_whirl"] = true
	if Sound != null and Sound.get("BGM") != null and is_instance_valid(Sound.BGM) and Sound.BGM.playing and str(Sound.get("current_bgm_path")) != "":
		world["bgm"] = str(Sound.current_bgm_path).get_file().get_basename()

	return world

func _build_self_public(world = null):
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
		var facing = dmap.get(int(p.direction), "down")
		pub["position"] = {"x": int(p.nowPos.x), "y": int(p.nowPos.y)}
		pub["facing"] = facing
		pub["pulling"] = bool(p.is_pull_locking_event)
		if pub["pulling"] and p.get("pulling_event") != null and is_instance_valid(p.pulling_event):
			var pe = p.pulling_event
			pub["pulling_target"] = {"x": int(pe.nowPos.x), "y": int(pe.nowPos.y), "char": _visible_text(pe, pe.text)}
		var dvec = {"down": Vector2(0, 1), "up": Vector2(0, -1), "left": Vector2(-1, 0), "right": Vector2(1, 0)}.get(facing, Vector2(0, 1))
		var front_world = Vector2(int(p.nowPos.x) + int(dvec.x), int(p.nowPos.y) + int(dvec.y))
		if not gmap.is_in_bound(front_world):
			pub["facing_out_of_bounds"] = true
		elif typeof(world) == TYPE_DICTIONARY and world.has("grid_rows") and world.has("viewport"):
			var vp = world["viewport"]
			var flx = int(front_world.x) - int(vp.get("x", 0))
			var fly = int(front_world.y) - int(vp.get("y", 0))
			var grows = world["grid_rows"]
			if fly >= 0 and fly < grows.size():
				var frow = str(grows[fly])
				if flx >= 0 and flx < frow.length():
					pub["facing_char"] = frow.substr(flx, 1)
	return pub

func _collect_diff_events(world, pub):
	var evs = []
	var cur_map = world.get("map_name", "")
	if cur_map != "":
		if _prev_map_name != null and _prev_map_name != "" and cur_map != _prev_map_name:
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

	var cur_shake = bool(world.get("screen_shake", false))
	if cur_shake and not _prev_shake:
		evs.append({"kind": "screen_shake", "urgency": "background", "trust": "system", "text": "画面发生震动", "data": {"active": true}})
	_prev_shake = cur_shake

	var cur_legal = bool(world.get("sentence_legal_playing", false))
	if cur_legal and not _prev_sentence_legal:
		var lrect = world.get("sentence_legal_rect", {})
		var ltxt = str(lrect.get("text", "")) if typeof(lrect) == TYPE_DICTIONARY else ""
		var lmsg = ("改句/解谜生效！「%s」" % ltxt) if ltxt != "" else "改句/解谜生效！触发合法句子闪光与音效"
		evs.append({"kind": "sentence_legal", "urgency": "interrupt", "trust": "system", "text": lmsg, "data": lrect})
	_prev_sentence_legal = cur_legal

	var cur_esc_hint = bool(world.get("esc_hint_visible", false))
	if cur_esc_hint and not _prev_esc_hint:
		evs.append({"kind": "esc_hint", "urgency": "background", "trust": "system", "text": "屏幕提示：按 menu (Esc) 停下来思考/查看提示", "data": {"visible": true}})
	_prev_esc_hint = cur_esc_hint

	var cur_bf = bool(world.get("backspace_failed", false))
	if cur_bf and not _prev_backspace_fail:
		evs.append({"kind": "backspace_failed", "urgency": "background", "trust": "system", "text": "挥剑删字失败：面前文字不可删除", "data": {"facing_char": pub.get("facing_char", "")}})
	_prev_backspace_fail = cur_bf

	if _pull_failed_flag:
		_pull_failed_flag = false
		evs.append({"kind": "pull_failed", "urgency": "background", "trust": "system", "text": "拉字失败：面前没有可拉动的文字", "data": {"facing_char": pub.get("facing_char", "")}})

	if _pull_auto_unlocked_flag:
		_pull_auto_unlocked_flag = false
		evs.append({"kind": "pull_unlocked", "urgency": "background", "trust": "system", "text": "拉字锁定已自动解除（侧移或触发事件导致脱锁）", "data": {"pulling": false}})

	if _last_settled_action == "accept" and cur_mode == "map_explore" and str(pub.get("facing_char", "")) == "＿" and evs.empty():
		evs.append({"kind": "accept_empty", "urgency": "background", "trust": "system", "text": "面前 1 格为空位「＿」，交互无反应（交互仅对紧邻 1 格生效，请走近一格再按 accept）", "data": {"facing_char": "＿"}})

	if _last_settled_action == "backspace" and cur_mode == "map_explore" and not cur_bf and str(pub.get("facing_char", "")) in ["＿", ""] and evs.empty():
		evs.append({"kind": "backspace_empty", "urgency": "background", "trust": "system", "text": "面前 1 格为空位「＿」，挥剑删字无目标（请紧贴目标至距离 1 格）", "data": {"facing_char": "＿"}})

	if _last_settled_action == "move" and cur_mode == "map_explore" and _action_before_mode == "map_explore" and _action_before_pos != null and pub.has("position"):
		var cur_p = pub["position"]
		var cur_f = str(pub.get("facing", ""))
		if int(cur_p.x) == int(_action_before_pos.x) and int(cur_p.y) == int(_action_before_pos.y) and cur_f == _action_before_facing:
			if Global != null and Global.get_game_condition("被巨人抓住中"):
				evs.append({"kind": "struggled", "urgency": "background", "trust": "system", "text": "用力挣扎了一下（被巨人抓住中）", "data": {"direction": cur_f}})
			elif _saw_push_anim:
				evs.append({"kind": "word_pushed", "urgency": "background", "trust": "system", "text": "向 %s 推动了文字" % cur_f, "data": {"direction": cur_f}})
			else:
				var dvec_b = {"down": Vector2(0, 1), "up": Vector2(0, -1), "left": Vector2(-1, 0), "right": Vector2(1, 0)}.get(cur_f, Vector2.ZERO)
				var tx = int(cur_p.x) + int(dvec_b.x)
				var ty = int(cur_p.y) + int(dvec_b.y)
				var bpos = {"x": tx, "y": ty}
				var fc_b = str(pub.get("facing_char", ""))
				if bool(pub.get("facing_out_of_bounds", false)):
					evs.append({"kind": "move_blocked", "urgency": "background", "trust": "system", "text": "已到达地图边界，无法向 %s 继续前进" % cur_f, "data": {"reason": "map_boundary", "direction": cur_f, "blocked_pos": bpos}})
				elif fc_b == "＿" or fc_b == "":
					evs.append({"kind": "move_blocked", "urgency": "background", "trust": "system", "text": "向 %s 移动受阻：(%d,%d) 存在不可见阻挡/空气墙" % [cur_f, tx, ty], "data": {"reason": "invisible_wall", "direction": cur_f, "blocked_pos": bpos}})
				else:
					evs.append({"kind": "move_blocked", "urgency": "background", "trust": "system", "text": "向 %s 移动受阻：被「%s」挡住" % [cur_f, fc_b], "data": {"reason": "obstacle", "direction": cur_f, "blocked_pos": bpos, "facing_char": fc_b}})

	var cur_glow_sig = to_json(world.get("glowing_cells", []))
	if cur_glow_sig != "[]" and cur_glow_sig != _prev_glow_sig:
		var gcells = world.get("glowing_cells", [])
		var gchars = ""
		for gc in gcells:
			gchars += str(gc.get("char", ""))
		evs.append({"kind": "glow_appeared", "urgency": "background", "trust": "system", "text": "画面出现发光文字：「%s」" % gchars, "data": {"chars": gchars, "cells": gcells}})
	_prev_glow_sig = cur_glow_sig

	var cur_hl_sig = to_json(world.get("highlight_cells", []))
	if cur_hl_sig != "[]" and cur_hl_sig != _prev_highlight_sig:
		var htxt = str(world.get("highlight_text", ""))
		var hmsg = ("画面高亮提示：「%s」" % htxt) if htxt != "" else "画面出现文字高亮提示"
		evs.append({"kind": "text_highlight", "urgency": "background", "trust": "system", "text": hmsg, "data": {"text": htxt, "cells": world.get("highlight_cells", [])}})
	_prev_highlight_sig = cur_hl_sig

	var cur_evid = bool(world.get("ending_video_playing", false))
	if cur_evid and not _prev_ending_video:
		evs.append({"kind": "ending_video", "urgency": "background", "trust": "system", "text": "结局动画开始播放", "data": {"playing": true}})
	_prev_ending_video = cur_evid
	if cur_evid:
		var cur_cue_idx = int(world.get("ending_video_cue_index", -1))
		if cur_cue_idx >= 0 and cur_cue_idx != _prev_ending_cue_idx:
			var cap_txt = str(world.get("ending_video_caption", ""))
			if cap_txt != "":
				evs.append({"kind": "ending_caption", "urgency": "background", "trust": "system", "text": "结局动画字幕：" + cap_txt, "data": {"index": cur_cue_idx, "time": world.get("ending_video_time", 0.0), "text": cap_txt}})
		_prev_ending_cue_idx = cur_cue_idx
	else:
		_prev_ending_cue_idx = -1

	var cur_eye = bool(world.get("eye_opening", false))
	if cur_eye and not _prev_eye_opening:
		evs.append({"kind": "eye_opening", "urgency": "background", "trust": "system", "text": "黑暗中缓缓睁开双眼", "data": {"visible": true}})
	_prev_eye_opening = cur_eye

	var cur_save = bool(world.get("save_hint_visible", false))
	if cur_save and not _prev_save_hint:
		evs.append({"kind": "game_saved", "urgency": "background", "trust": "system", "text": "游戏已自动存档", "data": {"saved": true}})
	_prev_save_hint = cur_save

	var cur_sa_sig = to_json(world.get("sprite_animations", []))
	if cur_sa_sig != "[]" and cur_sa_sig != _prev_sprite_anim_sig:
		var sa_list = world.get("sprite_animations", [])
		evs.append({"kind": "sprite_animation", "urgency": "background", "trust": "system", "text": "触发精灵动画演出 (%d)" % sa_list.size(), "data": {"animations": sa_list}})
	_prev_sprite_anim_sig = cur_sa_sig

	var cur_bgm = str(world.get("bgm", ""))
	if cur_bgm != _prev_bgm:
		if cur_bgm != "":
			evs.append({"kind": "bgm_changed", "urgency": "background", "trust": "system", "text": "背景音乐：《%s》" % cur_bgm, "data": {"bgm": cur_bgm}})
		elif _prev_bgm != "":
			evs.append({"kind": "bgm_changed", "urgency": "background", "trust": "system", "text": "背景音乐停止", "data": {"bgm": ""}})
	_prev_bgm = cur_bgm

	if _recent_se_queue.size() > 0:
		var se_list = _recent_se_queue.duplicate()
		_recent_se_queue.clear()
		evs.append({"kind": "sound_effect", "urgency": "background", "trust": "system", "text": "听到音效: %s" % PoolStringArray(se_list).join(", "), "data": {"sounds": se_list}})

	if pub.has("position"):
		_prev_pos = pub.position.duplicate()
	if pub.has("facing"):
		_prev_dir = pub.facing
	return evs

func _compute_action_feedback(pending, mode_info, world, pub, diff_evs):
	var action = str(pending.action)
	var cur_mode = str(mode_info.mode)
	for ev in diff_evs:
		var kind = str(ev.get("kind", ""))
		if kind == "backspace_failed":
			return {"outcome": "blocked", "reason": "backspace_failed", "summary": "挥剑删字失败：面前文字不可删除"}
		if kind == "backspace_empty":
			return {"outcome": "no_effect", "reason": "backspace_empty", "summary": "面前 1 格为空位「＿」，挥剑删字无目标"}
		if kind == "pull_failed":
			return {"outcome": "blocked", "reason": "pull_failed", "summary": "拉字失败：面前没有可拉动的文字"}
		if kind == "accept_empty":
			return {"outcome": "no_effect", "reason": "accept_empty", "summary": "面前 1 格为空位「＿」，交互无反应"}
		if kind == "move_blocked":
			return {"outcome": "blocked", "reason": "move_blocked", "summary": str(ev.get("text", "移动受阻"))}
	if action == "pull_lock" and cur_mode == "map_explore" and not bool(pub.get("pulling", false)):
		return {"outcome": "blocked", "reason": "pull_failed", "summary": "拉字失败：面前没有可拉动的文字"}
	if (str(pending.before_mode) == "map_explore" and (cur_mode in ["cutscene", "dialogue_typing", "dialogue_wait"])) or bool(world.get("ending_video_playing", false)):
		return {"outcome": "triggered_cutscene", "reason": cur_mode, "summary": "动作触发剧情/对白演出"}
	if action == "move" and cur_mode == "map_explore" and pending.before_pos != null and pub.has("position"):
		var bp = pending.before_pos
		var cp = pub["position"]
		var cur_facing = str(pub.get("facing", ""))
		if int(cp.x) == int(bp.x) and int(cp.y) == int(bp.y) and cur_facing != str(pending.before_facing):
			return {"outcome": "turned", "reason": "facing_changed", "summary": "仅原地转向 %s -> %s" % [str(pending.before_facing), cur_facing]}
	var cur_map = str(world.get("map_name", ""))
	var cur_grid_sig = to_json(world.get("grid_rows", []))
	var has_major_ev = false
	for ev in diff_evs:
		var k = str(ev.get("kind", ""))
		if k in ["sentence_legal", "power_changed", "map_changed", "mode_changed"]:
			has_major_ev = true
			break
	if cur_mode == str(pending.before_mode) and cur_map == str(pending.before_map) and cur_grid_sig == str(pending.before_grid_sig) and not has_major_ev:
		if action == "backspace":
			return {"outcome": "no_effect", "reason": "backspace_no_effect", "summary": "删字未产生可见变化"}
		if action == "split" and not world.has("sprite_animations"):
			return {"outcome": "no_effect", "reason": "split_no_effect", "summary": "拆字未产生可见变化"}
		if action == "accept" and cur_mode == "map_explore" and diff_evs.empty():
			return {"outcome": "no_effect", "reason": "accept_no_effect", "summary": "交互未产生可见反应"}
	return {"outcome": "applied"}

func _maybe_push_state(force):
	if _peers.empty() and _pending_ack == null:
		return
	var mode_info = _get_mode_info()
	var world = _build_world_state(mode_info)
	var pub = _build_self_public(world)
	var sig = to_json({"w": world, "p": pub})
	if not force and _pending_ack == null and sig == _last_state_sig and _recent_se_queue.empty():
		return
	_last_state_sig = sig
	_last_pushed_mode = mode_info.mode
	_last_pushed_stale = bool(mode_info.stale)
	_last_pushed_grid_sig = to_json(world.get("grid_rows", []))
	_last_pushed_map = str(world.get("map_name", ""))
	var diff_evs = _collect_diff_events(world, pub)
	_frame_id += 1
	for dev in diff_evs:
		var dk = str(dev.get("kind", ""))
		if str(dev.get("urgency", "")) == "interrupt" or dk == "mode_changed" or dk == "map_changed" or dk == "power_changed":
			_last_critical_frame_id = _frame_id
			break
	if _pending_ack != null:
		var pending = _pending_ack
		_pending_ack = null
		var fb = _compute_action_feedback(pending, mode_info, world, pub, diff_evs)
		var ack = {
			"type": "action_ack",
			"action_id": str(pending.action_id),
			"ok": true,
			"settled_frame_id": _frame_id,
			"transitioning": bool(mode_info.stale),
			"feedback": fb
		}
		if str(pending.action_id) != "":
			if _seen_action_ids.size() > 512:
				_seen_action_ids.clear()
			_seen_action_ids[str(pending.action_id)] = ack.duplicate()
		if _peers.has(int(pending.peer_id)):
			_send_json(int(pending.peer_id), ack)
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
	var pub = _build_self_public(world)
	_last_pushed_grid_sig = to_json(world.get("grid_rows", []))
	_last_pushed_map = str(world.get("map_name", ""))
	if _frame_id == 0:
		_frame_id = 1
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
	if _pending_ack != null and action_id != "" and str(_pending_ack.action_id) == action_id:
		return
	if _settle_active:
		_send_json(id, {
			"type": "action_ack",
			"action_id": action_id,
			"ok": false,
			"error": "illegal_action",
			"detail": "Previous action is still settling.",
			"transitioning": true,
			"feedback": {"outcome": "blocked", "reason": "settling", "summary": "上一动作尚未结算完成"}
		})
		return
	if not msg.has("frame_id") or not (typeof(msg.get("frame_id")) in [TYPE_INT, TYPE_REAL]):
		_send_json(id, {"type": "action_ack", "action_id": action_id, "ok": false, "error": "invalid_params", "detail": "frame_id is required and must be an integer."})
		return
	var req_fid = int(msg.get("frame_id"))
	if _frame_id > 0 and req_fid != _frame_id:
		_send_json(id, {"type": "action_ack", "action_id": action_id, "ok": false, "error": "stale_frame", "detail": "Stale/mismatched frame_id=%d (current=%d)" % [req_fid, _frame_id]})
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
	if not is_allowed:
		var rej = {
			"type": "action_ack",
			"action_id": action_id,
			"ok": false,
			"error": "illegal_action",
			"detail": "Action '%s' is not allowed in mode '%s'" % [action, mode_info.mode],
			"transitioning": bool(mode_info.stale),
			"feedback": {
				"outcome": "blocked",
				"reason": "illegal_action",
				"summary": "Action '%s' is not allowed in mode '%s'" % [action, mode_info.mode]
			}
		}
		if action_id != "":
			if _seen_action_ids.size() > 512:
				_seen_action_ids.clear()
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
				if bool(params.get("dash", false)):
					_tap_action("ui_shift", 6)
				_tap_action("ui_" + dir, 4)
				ok = true
			else:
				err_code = "invalid_params"
				detail = "direction must be one of up/down/left/right"
		"skip_dialogue":
			_tap_action("ui_skip", 10)
			ok = true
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
				_pending_pull_check = 4
				ok = true
			else:
				err_code = "illegal_action"
				detail = "push/pull power not unlocked"
		"pull_unlock":
			_pending_pull_check = 0
			_set_pull_lock(false)
			ok = true
		"split":
			if Global.player_status.get("has_split_power", false) or Global.get_game_condition("四目頭盔教學中"):
				_tap_action("ui_tab")
				ok = true
			else:
				err_code = "illegal_action"
				detail = "split power not unlocked"
		"undo":
			if Global.player_status.get("has_ctrl_z_power", false) or Global.get_game_condition("安度藥水教學中"):
				_tap_action("ui_ctrl")
				_tap_action("ui_z")
				ok = true
			else:
				err_code = "illegal_action"
				detail = "ctrl_z power not unlocked"
		"save":
			_tap_action("ui_ctrl")
			_tap_action("ui_s")
			ok = true
		"toggle_lang":
			if Global != null and bool(Global.get("has_ts_mode")):
				_tap_action("ui_translate")
				ok = true
			else:
				err_code = "illegal_action"
				detail = "has_ts_mode is disabled"
		_:
			err_code = "illegal_action"
			detail = "Unsupported action: " + action

	if not ok:
		var err_ack = {
			"type": "action_ack",
			"action_id": action_id,
			"ok": false,
			"error": err_code,
			"detail": detail,
			"transitioning": bool(mode_info.stale),
			"feedback": {
				"outcome": "blocked",
				"reason": err_code,
				"summary": detail
			}
		}
		if action_id != "":
			if _seen_action_ids.size() > 512:
				_seen_action_ids.clear()
			_seen_action_ids[action_id] = err_ack.duplicate()
		_send_json(id, err_ack)
		return

	_action_before_mode = mode_info.mode
	_action_before_pos = null
	_action_before_facing = ""
	var gmap_a = Global.game_map if Global != null else null
	if gmap_a != null and is_instance_valid(gmap_a) and gmap_a.player != null and is_instance_valid(gmap_a.player):
		var pa = gmap_a.player
		var dmap_a = {2: "down", 4: "left", 6: "right", 8: "up"}
		_action_before_pos = {"x": int(pa.nowPos.x), "y": int(pa.nowPos.y)}
		_action_before_facing = dmap_a.get(int(pa.direction), "down")
	_pending_ack = {
		"peer_id": id,
		"action_id": action_id,
		"action": action,
		"before_mode": _action_before_mode,
		"before_pos": _action_before_pos,
		"before_facing": _action_before_facing,
		"before_map": _last_pushed_map,
		"before_grid_sig": _last_pushed_grid_sig
	}
	if action == "wait":
		_maybe_push_state(true)
	else:
		_saw_push_anim = false
		_saw_backspace_fail = false
		_settle_active = true
		_settle_action = action
		_settle_min_frames = 6 if (action == "pull_lock" or action == "backspace") else 4
		_settle_max_frames = 75
		_settle_stable_frames = 0
