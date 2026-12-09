-- FFXIVStaticParse schema (SQLite)

CREATE TABLE app_setting (
	"key" VARCHAR(64) NOT NULL, 
	value TEXT NOT NULL, 
	updated_at INTEGER NOT NULL, 
	PRIMARY KEY ("key")
)

CREATE TABLE audit_log (
	id INTEGER NOT NULL, 
	actor_type VARCHAR(10) NOT NULL, 
	actor_id INTEGER, 
	action VARCHAR(64) NOT NULL, 
	target_type VARCHAR(32), 
	target_id INTEGER, 
	detail_json TEXT, 
	created_at INTEGER NOT NULL, 
	PRIMARY KEY (id)
)

CREATE TABLE project (
	id INTEGER NOT NULL, 
	name VARCHAR(80) NOT NULL, 
	content_type VARCHAR(16) NOT NULL, 
	zone_id INTEGER, 
	day_offset INTEGER NOT NULL, 
	status VARCHAR(16) NOT NULL, 
	cleared_at INTEGER, 
	access_mode VARCHAR(16) NOT NULL, 
	access_password_hash VARCHAR(255), 
	note TEXT, 
	created_at INTEGER NOT NULL, 
	updated_at INTEGER NOT NULL, 
	clear_span_days INTEGER, 
	clear_effective_ms INTEGER, 
	clear_snapshot_at INTEGER, 
	clear_snapshot_version INTEGER DEFAULT '1' NOT NULL, 
	clear_first_kill_at INTEGER, 
	PRIMARY KEY (id)
)

CREATE TABLE calendar_day_note (
	id INTEGER NOT NULL, 
	project_id INTEGER NOT NULL, 
	date VARCHAR(10) NOT NULL, 
	text TEXT NOT NULL, 
	created_at INTEGER NOT NULL, 
	updated_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_day_note_project_day UNIQUE (project_id, date), 
	FOREIGN KEY(project_id) REFERENCES project (id) ON DELETE CASCADE
)

CREATE TABLE character (
	id INTEGER NOT NULL, 
	project_id INTEGER NOT NULL, 
	name VARCHAR(80) NOT NULL, 
	name_norm VARCHAR(80) NOT NULL, 
	server VARCHAR(60) NOT NULL, 
	server_norm VARCHAR(60) NOT NULL, 
	job VARCHAR(32), 
	note TEXT, 
	created_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_character_project_name_server UNIQUE (project_id, name_norm, server_norm), 
	FOREIGN KEY(project_id) REFERENCES project (id) ON DELETE CASCADE
)

CREATE TABLE project_lifecycle (
	project_id INTEGER NOT NULL, 
	ended_on VARCHAR(10), 
	ended_at INTEGER, 
	updated_at INTEGER NOT NULL, 
	PRIMARY KEY (project_id), 
	FOREIGN KEY(project_id) REFERENCES project (id) ON DELETE CASCADE
)

CREATE TABLE project_link (
	id INTEGER NOT NULL, 
	project_id INTEGER NOT NULL, 
	label VARCHAR(60) NOT NULL, 
	url TEXT NOT NULL, 
	sort_order INTEGER NOT NULL, 
	created_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(project_id) REFERENCES project (id) ON DELETE CASCADE
)

CREATE TABLE report (
	id INTEGER NOT NULL, 
	project_id INTEGER NOT NULL, 
	host VARCHAR(10) NOT NULL, 
	code VARCHAR(32) NOT NULL, 
	url TEXT, 
	title TEXT, 
	start_at INTEGER, 
	end_at INTEGER, 
	revision INTEGER, 
	visibility VARCHAR(16), 
	zone_name VARCHAR(80), 
	encounter_id INTEGER, 
	encounter_name VARCHAR(120), 
	phase_meta TEXT, 
	sync_status VARCHAR(16) NOT NULL, 
	last_error TEXT, 
	fetched_at INTEGER, 
	created_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_report_project_host_code UNIQUE (project_id, host, code), 
	FOREIGN KEY(project_id) REFERENCES project (id) ON DELETE CASCADE
)

CREATE TABLE report_watch (
	id INTEGER NOT NULL, 
	project_id INTEGER NOT NULL, 
	source_type VARCHAR(16) NOT NULL, 
	source_value VARCHAR(64) NOT NULL, 
	patterns TEXT NOT NULL, 
	mode VARCHAR(16) NOT NULL, 
	enabled INTEGER NOT NULL, 
	last_checked_at INTEGER, 
	last_result TEXT, 
	created_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(project_id) REFERENCES project (id) ON DELETE CASCADE
)

CREATE TABLE schedule_occurrence (
	id INTEGER NOT NULL, 
	project_id INTEGER NOT NULL, 
	occ_date VARCHAR(10) NOT NULL, 
	start_at INTEGER NOT NULL, 
	end_at INTEGER NOT NULL, 
	kind VARCHAR(16) NOT NULL, 
	moved_from_start INTEGER, 
	moved_from_end INTEGER, 
	handover BOOLEAN DEFAULT 0 NOT NULL, 
	note TEXT, 
	updated_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_occurrence_project_start UNIQUE (project_id, start_at), 
	FOREIGN KEY(project_id) REFERENCES project (id) ON DELETE CASCADE
)

CREATE TABLE schedule_version (
	id INTEGER NOT NULL, 
	project_id INTEGER NOT NULL, 
	label VARCHAR(80) NOT NULL, 
	starts_on VARCHAR(10) NOT NULL, 
	ends_on VARCHAR(10), 
	created_at INTEGER NOT NULL, 
	updated_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(project_id) REFERENCES project (id) ON DELETE CASCADE
)

CREATE TABLE attendance (
	id INTEGER NOT NULL, 
	occurrence_id INTEGER NOT NULL, 
	character_id INTEGER NOT NULL, 
	status VARCHAR(16) NOT NULL, 
	source VARCHAR(8) NOT NULL, 
	note TEXT, 
	updated_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_attendance_occ_character UNIQUE (occurrence_id, character_id), 
	FOREIGN KEY(occurrence_id) REFERENCES schedule_occurrence (id) ON DELETE CASCADE, 
	FOREIGN KEY(character_id) REFERENCES character (id) ON DELETE CASCADE
)

CREATE TABLE occurrence_meta (
	occurrence_id INTEGER NOT NULL, 
	original_start_at INTEGER, 
	original_end_at INTEGER, 
	updated_at INTEGER NOT NULL, 
	PRIMARY KEY (occurrence_id), 
	FOREIGN KEY(occurrence_id) REFERENCES schedule_occurrence (id) ON DELETE CASCADE
)

CREATE TABLE roster_assignment (
	id INTEGER NOT NULL, 
	project_id INTEGER NOT NULL, 
	character_id INTEGER NOT NULL, 
	job VARCHAR(32), 
	position VARCHAR(8) NOT NULL, 
	kind VARCHAR(16) NOT NULL, 
	starts_on VARCHAR(10) NOT NULL, 
	ends_on VARCHAR(10), 
	owner_character_id INTEGER, 
	note TEXT, 
	created_at INTEGER NOT NULL, 
	updated_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(project_id) REFERENCES project (id) ON DELETE CASCADE, 
	FOREIGN KEY(character_id) REFERENCES character (id) ON DELETE CASCADE, 
	FOREIGN KEY(owner_character_id) REFERENCES character (id) ON DELETE SET NULL
)

CREATE TABLE schedule_version_rule (
	id INTEGER NOT NULL, 
	version_id INTEGER NOT NULL, 
	weekday INTEGER NOT NULL, 
	start_minute INTEGER NOT NULL, 
	end_minute INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(version_id) REFERENCES schedule_version (id) ON DELETE CASCADE
)

CREATE TABLE session (
	id INTEGER NOT NULL, 
	project_id INTEGER NOT NULL, 
	start_at INTEGER NOT NULL, 
	end_at INTEGER NOT NULL, 
	kind VARCHAR(16) NOT NULL, 
	kind_source VARCHAR(8) NOT NULL, 
	occurrence_id INTEGER, 
	note TEXT, 
	updated_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(project_id) REFERENCES project (id) ON DELETE CASCADE, 
	FOREIGN KEY(occurrence_id) REFERENCES schedule_occurrence (id) ON DELETE SET NULL
)

CREATE TABLE fight (
	id INTEGER NOT NULL, 
	report_id INTEGER NOT NULL, 
	project_id INTEGER NOT NULL, 
	fight_id INTEGER, 
	encounter_id INTEGER, 
	zone_name VARCHAR(80), 
	start_at INTEGER NOT NULL, 
	end_at INTEGER NOT NULL, 
	dur_ms INTEGER NOT NULL, 
	is_kill INTEGER NOT NULL, 
	is_trash INTEGER NOT NULL, 
	boss_pct FLOAT, 
	fight_pct FLOAT, 
	last_phase INTEGER, 
	phase_json TEXT, 
	phase_meta TEXT, 
	session_id INTEGER, 
	kind VARCHAR(16), 
	comp_hash VARCHAR(64), 
	roster_cover VARCHAR(8), 
	created_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_fight_report_fight UNIQUE (report_id, fight_id), 
	FOREIGN KEY(report_id) REFERENCES report (id) ON DELETE CASCADE, 
	FOREIGN KEY(project_id) REFERENCES project (id) ON DELETE CASCADE, 
	FOREIGN KEY(session_id) REFERENCES session (id) ON DELETE SET NULL
)

CREATE TABLE occurrence_attendance (
	id INTEGER NOT NULL, 
	occurrence_id INTEGER NOT NULL, 
	character_id INTEGER NOT NULL, 
	assignment_id INTEGER, 
	status VARCHAR(16) NOT NULL, 
	is_expected INTEGER NOT NULL, 
	created_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(occurrence_id) REFERENCES schedule_occurrence (id) ON DELETE CASCADE, 
	FOREIGN KEY(character_id) REFERENCES character (id) ON DELETE CASCADE, 
	FOREIGN KEY(assignment_id) REFERENCES roster_assignment (id) ON DELETE SET NULL
)

CREATE TABLE session_position (
	id INTEGER NOT NULL, 
	session_id INTEGER NOT NULL, 
	character_id INTEGER NOT NULL, 
	position VARCHAR(8) NOT NULL, 
	updated_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_session_position UNIQUE (session_id, character_id), 
	FOREIGN KEY(session_id) REFERENCES session (id) ON DELETE CASCADE, 
	FOREIGN KEY(character_id) REFERENCES character (id) ON DELETE CASCADE
)

CREATE TABLE fight_participant (
	id INTEGER NOT NULL, 
	fight_id INTEGER NOT NULL, 
	actor_id INTEGER NOT NULL, 
	character_id INTEGER, 
	name_snapshot VARCHAR(80) NOT NULL, 
	server_snapshot VARCHAR(60), 
	job VARCHAR(32), 
	role VARCHAR(16), 
	matched_by VARCHAR(16) NOT NULL, 
	is_guest INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_participant_fight_actor UNIQUE (fight_id, actor_id), 
	FOREIGN KEY(fight_id) REFERENCES fight (id) ON DELETE CASCADE, 
	FOREIGN KEY(character_id) REFERENCES character (id) ON DELETE SET NULL
)

CREATE TABLE fight_phase_dps (
	id INTEGER NOT NULL, 
	fight_id INTEGER NOT NULL, 
	phase INTEGER NOT NULL, 
	window_ms INTEGER NOT NULL, 
	downtime_ms INTEGER NOT NULL, 
	team_damage FLOAT NOT NULL, 
	players_json TEXT NOT NULL, 
	casts_json TEXT NOT NULL, 
	report_revision INTEGER, 
	fetched_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_fight_phase_dps UNIQUE (fight_id, phase), 
	FOREIGN KEY(fight_id) REFERENCES fight (id) ON DELETE CASCADE
)

CREATE TABLE fight_position_override (
	id INTEGER NOT NULL, 
	fight_id INTEGER NOT NULL, 
	assignment_id INTEGER, 
	position VARCHAR(8) NOT NULL, 
	updated_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(fight_id) REFERENCES fight (id) ON DELETE CASCADE, 
	FOREIGN KEY(assignment_id) REFERENCES roster_assignment (id) ON DELETE CASCADE
)

CREATE INDEX idx_audit_time ON audit_log (created_at)
CREATE INDEX idx_day_note_project_day ON calendar_day_note (project_id, date)
CREATE INDEX idx_project_link_sort ON project_link (project_id, sort_order)
CREATE INDEX idx_occ_project_time ON schedule_occurrence (project_id, start_at)
CREATE INDEX idx_schedule_version_project_dates ON schedule_version (project_id, starts_on, ends_on)
CREATE INDEX idx_assignment_project_job ON roster_assignment (project_id, job)
CREATE INDEX idx_assignment_project_dates ON roster_assignment (project_id, starts_on, ends_on)
CREATE INDEX idx_assignment_character ON roster_assignment (character_id)
CREATE INDEX idx_version_rule_version ON schedule_version_rule (version_id)
CREATE INDEX idx_session_project ON session (project_id, start_at)
CREATE INDEX idx_fight_project_time ON fight (project_id, start_at)
CREATE INDEX idx_fight_session ON fight (session_id)
CREATE INDEX idx_occ_attendance_occurrence ON occurrence_attendance (occurrence_id)
CREATE UNIQUE INDEX uq_occ_attendance_legacy ON occurrence_attendance (occurrence_id, character_id) WHERE assignment_id IS NULL
CREATE UNIQUE INDEX uq_occ_attendance_assignment ON occurrence_attendance (occurrence_id, assignment_id) WHERE assignment_id IS NOT NULL
CREATE INDEX idx_session_position_session ON session_position (session_id)
CREATE INDEX idx_participant_character ON fight_participant (character_id)
CREATE INDEX idx_fight_phase_dps_fight ON fight_phase_dps (fight_id, phase)
CREATE INDEX idx_fight_position_fight ON fight_position_override (fight_id)
CREATE UNIQUE INDEX uq_fight_position_assignment ON fight_position_override (fight_id, assignment_id) WHERE assignment_id IS NOT NULL
