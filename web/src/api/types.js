/**
 * JSDoc type contracts for Hikayat Web API payloads, turn transport, and WebSocket events.
 * Zero runtime impact (type definitions only).
 */

/**
 * @typedef {Error & { status?: number, isUserAbort?: boolean }} ApiError
 */

/**
 * @typedef {RequestInit & {
 *   timeout?: number,
 *   idempotencyKey?: string,
 *   headers?: Record<string, string>,
 * }} ApiCallOptions
 */

/**
 * @typedef {{
 *   user_id: number,
 *   username?: string,
 *   display_name?: string,
 *   auth_token?: string,
 *   is_guest?: boolean,
 *   is_admin?: boolean,
 * }} AuthUser
 */

/**
 * @typedef {WebSocket & {
 *   _pingInterval?: ReturnType<typeof setInterval> | null,
 *   _intentionalClose?: boolean,
 *   _sessionId?: string | number,
 *   _authToken?: string,
 * }} HikayatWebSocket
 */

/**
 * @typedef {{
 *   label: string,
 *   stat?: string,
 *   requirement?: number,
 *   mp_cost?: number,
 *   chance?: number,
 *   target_location?: string,
 *   target_node_id?: string,
 *   target_prop_slug?: string,
 *   prop_action?: string,
 *   ends_dialogue?: boolean,
 *   topic_id?: string,
 *   category?: string,
 *   action_lens?: string,
 * }} SessionChoice
 */

/**
 * @typedef {{
 *   type?: string,
 *   turn?: number,
 *   user?: string,
 *   action?: string,
 *   label?: string,
 *   summary?: string,
 *   stat?: string,
 *   tier?: string,
 *   tier_label?: string,
 *   chance?: number,
 *   roll?: number,
 *   requirement?: number,
 *   scene_title?: string,
 *   location?: string,
 *   narrative?: string,
 *   outcome_narrative?: string,
 *   next_narrative?: string,
 *   scene_image_url?: string | null,
 *   scene_image_orientation?: string,
 *   check?: Record<string, any>,
 *   check_breakdown?: Record<string, any> | null,
 *   outcome?: Record<string, any> | string,
 * }} HistoryEntry
 */

/**
 * @typedef {{
 *   turn_id?: string | null,
 *   status?: string,
 *   action?: Record<string, any> | null,
 * }} InFlightTurn
 */

/**
 * @typedef {{
 *   turn_id?: string | null,
 *   error?: string,
 * }} LastTurnError
 */

/**
 * @typedef {{
 *   active?: boolean,
 *   detection_meter?: number,
 *   alert_level?: string,
 *   actors?: Record<string, any>,
 * }} StealthState
 */

/**
 * @typedef {{
 *   id: number | string,
 *   scenario?: string,
 *   mode?: string,
 *   capacity?: number,
 *   status?: string,
 *   host_user_id?: number,
 *   turn_count?: number,
 *   current_day?: number,
 *   current_minute?: number,
 *   current_location?: string,
 *   current_node_id?: string,
 *   scene_title?: string,
 *   narrative?: string,
 *   choices?: SessionChoice[],
 *   history?: HistoryEntry[],
 *   current_npcs?: Array<Record<string, any>>,
 *   nearby_enemies?: Array<Record<string, any>>,
 *   party_members?: Array<Record<string, any>>,
 *   image_gen_enabled?: boolean | number | string,
 *   scene_image_url?: string | null,
 *   scene_image_orientation?: string,
 *   stealth_state?: StealthState,
 *   stealth_badge?: Record<string, any> | string | null,
 *   conversation_lock?: string | null,
 *   active_dialogue_mood?: Record<string, any> | null,
 *   in_flight_turn?: InFlightTurn | null,
 *   last_turn_error?: LastTurnError | null,
 *   world_pulse?: Record<string, any> | null,
 *   realty?: Record<string, any> | null,
 *   contracts?: Array<Record<string, any>>,
 *   contracts_overview?: Record<string, any>,
 *   contracts_sync_ts?: number,
 *   non_lethal_mode?: boolean,
 * }} SessionState
 */

/**
 * @typedef {{
 *   session_id: number | string,
 *   user_id: number,
 *   choice_index: number | null,
 *   custom_action_text: string | null,
 *   direct_choice: SessionChoice | Record<string, any> | null,
 *   combat_target: string | null,
 *   intent: string | null,
 *   sub_intent: string | null,
 *   target_npc: string | null,
 *   target_prop_slug: string | null,
 *   prop_action: string | null,
 *   item_id: number | string | null,
 *   target_type: string | null,
 *   target_name: string | null,
 *   target_user_id: number | null,
 *   use_mode: string | null,
 *   skip_minutes: number | null,
 *   sleep_mode: string | null,
 *   is_stealth: boolean,
 *   stance: string | null,
 *   action: Record<string, any>,
 *   async_ws: boolean,
 *   autosave_periodic: boolean,
 * }} TurnActionPayload
 */

/**
 * @typedef {{
 *   type: string,
 *   code?: string,
 *   max_length?: number,
 *   turn_id?: string | null,
 *   session_id?: number | string,
 *   user_id?: number,
 *   sender?: string,
 *   message?: string,
 *   text?: string,
 *   field?: 'outcome_narrative' | 'next_narrative' | string,
 *   action?: Record<string, any> | null,
 *   session?: SessionState,
 *   sync_timestamp?: number,
 *   error?: string,
 *   reason?: string,
 *   non_lethal_mode?: boolean,
 *   waiting_count?: number,
 *   locked_picks?: number,
 *   total?: number,
 *   image_url?: string,
 *   orientation?: string,
 *   members?: Array<Record<string, any>>,
 *   world_pulse?: Record<string, any>,
 *   realty?: Record<string, any>,
 *   overview?: Record<string, any>,
 *   contracts?: Array<Record<string, any>>,
 *   stealth_state?: StealthState,
 *   stealth_badge?: Record<string, any> | string | null,
 *   choices?: SessionChoice[],
 * }} WsEvent
 */

/**
 * @typedef {{
 *   is_open: boolean,
 *   cooldown_remaining_s: number,
 * }} CircuitBreakerStatus
 */

/**
 * @typedef {{
 *   timestamp: number,
 *   model: string,
 *   latency_ms: number,
 *   ttft_ms?: number | null,
 *   tokens_per_sec?: number | null,
 *   prompt_tokens: number,
 *   completion_tokens: number,
 *   cached_tokens: number | null,
 *   success: boolean,
 *   error: string | null,
 * }} TelemetryCallRecord
 */

/**
 * @typedef {{
 *   timestamp?: number,
 *   session_id?: number | null,
 *   turn_id?: string | null,
 *   preload_ms: number,
 *   classify_ms: number,
 *   mechanics_ms: number,
 *   prompt_build_ms: number,
 *   llm_ttft_ms: number,
 *   llm_stream_ms: number,
 *   post_process_ms: number,
 *   db_commit_ms: number,
 *   enrich_ms: number,
 *   ws_broadcast_ms: number,
 *   total_ms: number,
 * }} TurnWaterfallEntry
 */

/**
 * @typedef {{
 *   total_calls: number,
 *   successful_calls: number,
 *   failed_calls: number,
 *   fallback_activations: number,
 *   total_prompt_tokens: number,
 *   total_completion_tokens: number,
 *   total_cached_prompt_tokens: number,
 *   cache_reported_prompt_tokens: number,
 *   cache_reported_calls: number,
 *   cache_reporting: string,
 *   cache_hit_ratio: number,
 *   avg_latency_ms: number,
 *   avg_ttft_ms?: number,
 *   p95_ttft_ms?: number,
 *   avg_tokens_per_sec?: number,
 *   active_cooldowns: Record<string, number>,
 *   circuit_breakers: Record<string, CircuitBreakerStatus>,
 *   recent_calls: TelemetryCallRecord[],
 *   turn_waterfalls?: TurnWaterfallEntry[],
 *   primary_model?: string,
 *   fallback_models?: string[],
 * }} TelemetrySnapshot
 */

/**
 * @typedef {{
 *   action?: Record<string, any> | null,
 *   outcomeText: string,
 *   nextText: string,
 * }} StreamingStateData
 */

/**
 * @typedef {{
 *   isStreaming: boolean,
 *   isThinking: boolean,
 *   streamingNarrative: string | null,
 *   streamingState: StreamingStateData | null,
 * }} StreamingSnapshot
 */

/**
 * @typedef {{
 *   getSnapshot: () => StreamingSnapshot,
 *   subscribe: (listener: () => void) => () => void,
 *   setIsStreaming: (next: boolean | ((prev: boolean) => boolean)) => void,
 *   setIsThinking: (next: boolean | ((prev: boolean) => boolean)) => void,
 *   setStreamingNarrative: (next: string | null | ((prev: string | null) => string | null)) => void,
 *   setStreamingState: (next: StreamingStateData | null | ((prev: StreamingStateData | null) => StreamingStateData | null)) => void,
 *   startStream: (action?: Record<string, any> | null) => void,
 *   appendChunk: (chunkText: string, field?: string) => void,
 *   resetStreamText: () => void,
 *   clearStream: () => void,
 * }} StreamingStore
 */

export {};
