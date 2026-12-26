# Basic skills

Skills marked BASIC in their source.

253 source-qualified entries. These are navigation indexes, not executable copies.
Levels are source labels, not independent assessments of difficulty or safety.

Regenerate with `python tools/index_text_skills.py`.

## 2D Lighting and Atmosphere Skill Library.txt

- [`draw_ambient_radial_glow`](../libraries/2D%20Lighting%20and%20Atmosphere%20Skill%20Library.txt#L116) — Additive Radial Light Halo
- [`draw_screen_vignette`](../libraries/2D%20Lighting%20and%20Atmosphere%20Skill%20Library.txt#L193) — Subtle Edge Screen Vignette
- [`create_fog_drift_layer`](../libraries/2D%20Lighting%20and%20Atmosphere%20Skill%20Library.txt#L317) — Drifting Mist & Fog Bands
- [`draw_light_shafts`](../libraries/2D%20Lighting%20and%20Atmosphere%20Skill%20Library.txt#L369) — Diagonal Sun / God-Ray Shafts
- [`create_ambient_pulse_light`](../libraries/2D%20Lighting%20and%20Atmosphere%20Skill%20Library.txt#L406) — Flickering Torch / Lantern Light Radius

## 2D Physics and Collision Skill Library.txt

- [`aabb_overlap`](../libraries/2D%20Physics%20and%20Collision%20Skill%20Library.txt#L12) — AABB Overlap Check
- [`circle_overlap`](../libraries/2D%20Physics%20and%20Collision%20Skill%20Library.txt#L71) — Circle vs Circle Overlap
- [`integrate_motion`](../libraries/2D%20Physics%20and%20Collision%20Skill%20Library.txt#L154) — Integrate Velocity, Gravity and Drag
- [`clamp_arena_bounds`](../libraries/2D%20Physics%20and%20Collision%20Skill%20Library.txt#L182) — Keep Entity Inside Arena Bounds
- [`apply_friction_stop`](../libraries/2D%20Physics%20and%20Collision%20Skill%20Library.txt#L250) — Ground Friction Deceleration

## 2d_rendering_and_vfx_skill_library.txt

- [`apply_camera_transform`](../libraries/2d_rendering_and_vfx_skill_library.txt#L19) — Apply 2D Camera Transform
- [`load_image_async`](../libraries/2d_rendering_and_vfx_skill_library.txt#L168) — Load Image With Promise
- [`draw_sprite_flipped`](../libraries/2d_rendering_and_vfx_skill_library.txt#L252) — Draw Horizontally Flipped Sprite
- [`draw_rounded_rect`](../libraries/2d_rendering_and_vfx_skill_library.txt#L286) — Draw Rounded Rectangle
- [`draw_ring_outline`](../libraries/2d_rendering_and_vfx_skill_library.txt#L328) — Draw Circle Outline / Ring
- [`draw_screen_flash`](../libraries/2d_rendering_and_vfx_skill_library.txt#L563) — Fullscreen Impact or Fade Overlay
- [`draw_vignette`](../libraries/2d_rendering_and_vfx_skill_library.txt#L597) — Draw Atmospheric Vignette
- [`draw_health_pip_row`](../libraries/2d_rendering_and_vfx_skill_library.txt#L632) — Draw Discrete Heart/Shield Pips
- [`draw_drop_shadow`](../libraries/2d_rendering_and_vfx_skill_library.txt#L666) — Draw Soft Elliptical Drop Shadow
- [`draw_pixel_grid_overlay`](../libraries/2d_rendering_and_vfx_skill_library.txt#L776) — Draw Debug Tile/World Grid
- [`draw_directional_arrow`](../libraries/2d_rendering_and_vfx_skill_library.txt#L812) — Draw Directional Indicator Arrow
- [`set_pixel_art_smoothing`](../libraries/2d_rendering_and_vfx_skill_library.txt#L927) — Toggle Crisp Pixel-Art Scaling

## AI and Game Logic Skill Library.txt

- [`ai_chase_target`](../libraries/AI%20and%20Game%20Logic%20Skill%20Library.txt#L12) — Direct Chase Steering
- [`ai_flee_target`](../libraries/AI%20and%20Game%20Logic%20Skill%20Library.txt#L40) — Direct Flee Away From Threat
- [`ai_patrol_waypoints`](../libraries/AI%20and%20Game%20Logic%20Skill%20Library.txt#L68) — Looping Waypoint Patrol
- [`ai_in_range`](../libraries/AI%20and%20Game%20Logic%20Skill%20Library.txt#L101) — Fast Range Check
- [`pick_nearest_entity`](../libraries/AI%20and%20Game%20Logic%20Skill%20Library.txt#L210) — Find Nearest Active Entity
- [`ai_wander_timer`](../libraries/AI%20and%20Game%20Logic%20Skill%20Library.txt#L237) — Periodic Random Wander Direction
- [`check_win_loss_state`](../libraries/AI%20and%20Game%20Logic%20Skill%20Library.txt#L264) — Evaluate Standard Win/Loss Condition
- [`create_grid_neighbors`](../libraries/AI%20and%20Game%20Logic%20Skill%20Library.txt#L289) — Get Walkable 4-Way Grid Neighbors

## Architecture Testing and Optimization Skill Library.txt

- [`create_event_bus`](../libraries/Architecture%20Testing%20and%20Optimization%20Skill%20Library.txt#L69) — Decoupled Pub/Sub Game Event Bus
- [`save_load_storage`](../libraries/Architecture%20Testing%20and%20Optimization%20Skill%20Library.txt#L115) — Safe JSON Save & Load With Version Fallback
- [`create_fps_monitor`](../libraries/Architecture%20Testing%20and%20Optimization%20Skill%20Library.txt#L219) — Rolling Frame Time & FPS Counter
- [`throttle_fixed_call`](../libraries/Architecture%20Testing%20and%20Optimization%20Skill%20Library.txt#L259) — Cooldown-Gated Periodic Task Runner
- [`assert_game_invariant`](../libraries/Architecture%20Testing%20and%20Optimization%20Skill%20Library.txt#L300) — Lightweight Runtime Invariant Assertion
- [`run_test_suite`](../libraries/Architecture%20Testing%20and%20Optimization%20Skill%20Library.txt#L332) — Minimal Zero-Dependency Assertion Runner
- [`clamp_delta_time`](../libraries/Architecture%20Testing%20and%20Optimization%20Skill%20Library.txt#L449) — Safe Frame Delta Time Clamp

## Complex Entities and Systems Skill Library.txt

- [`attach_child_part`](../libraries/Complex%20Entities%20and%20Systems%20Skill%20Library.txt#L19) — Multi-Part Entity World Transform Attachment
- [`migrate_save_data`](../libraries/Complex%20Entities%20and%20Systems%20Skill%20Library.txt#L214) — Versioned Save Schema Migrator
- [`create_cooldown_map`](../libraries/Complex%20Entities%20and%20Systems%20Skill%20Library.txt#L260) — Named Cooldown Timer Registry
- [`create_entity_factory`](../libraries/Complex%20Entities%20and%20Systems%20Skill%20Library.txt#L303) — Blueprint Entity Factory Registry
- [`create_tag_set`](../libraries/Complex%20Entities%20and%20Systems%20Skill%20Library.txt#L343) — Entity Status & Condition Tag Set
- [`create_world_clock`](../libraries/Complex%20Entities%20and%20Systems%20Skill%20Library.txt#L426) — Game Simulation & Day/Phase Clock

## core_engine_and_math_skill_library.txt

- [`vec2_create`](../libraries/core_engine_and_math_skill_library.txt#L20) — Create 2D Vector
- [`vec2_add`](../libraries/core_engine_and_math_skill_library.txt#L49) — Add Two 2D Vectors
- [`vec2_sub`](../libraries/core_engine_and_math_skill_library.txt#L79) — Subtract Two 2D Vectors
- [`vec2_scale`](../libraries/core_engine_and_math_skill_library.txt#L109) — Scale 2D Vector
- [`vec2_length`](../libraries/core_engine_and_math_skill_library.txt#L139) — Get 2D Vector Magnitude
- [`vec2_normalize`](../libraries/core_engine_and_math_skill_library.txt#L168) — Normalize 2D Vector
- [`vec2_distance_sq`](../libraries/core_engine_and_math_skill_library.txt#L290) — Squared Distance Between Two Points
- [`deg_to_rad`](../libraries/core_engine_and_math_skill_library.txt#L324) — Convert Degrees to Radians
- [`rad_to_deg`](../libraries/core_engine_and_math_skill_library.txt#L353) — Convert Radians to Degrees
- [`ease_out_quad`](../libraries/core_engine_and_math_skill_library.txt#L472) — Ease-Out Quadratic Curve
- [`ease_in_out_cubic`](../libraries/core_engine_and_math_skill_library.txt#L501) — Ease-In-Out Cubic Curve
- [`map_range`](../libraries/core_engine_and_math_skill_library.txt#L530) — Remap Number Between Ranges
- [`create_timer`](../libraries/core_engine_and_math_skill_library.txt#L668) — Reusable One-Shot or Repeating Timer
- [`create_object_id_map`](../libraries/core_engine_and_math_skill_library.txt#L1006) — Fast Integer-Keyed Entity Map

## CSS Animations and Mobile UI Skill Library.txt

- [`css_mobile_fullscreen_lock`](../libraries/CSS%20Animations%20and%20Mobile%20UI%20Skill%20Library.txt#L13) — Fullscreen Mobile Game Viewport Lock
- [`css_safe_area_hud`](../libraries/CSS%20Animations%20and%20Mobile%20UI%20Skill%20Library.txt#L44) — Safe-Area Mobile HUD Overlay
- [`css_button_press_feedback`](../libraries/CSS%20Animations%20and%20Mobile%20UI%20Skill%20Library.txt#L76) — Tactile Button Hover & Active Animation
- [`css_keyframe_pulse`](../libraries/CSS%20Animations%20and%20Mobile%20UI%20Skill%20Library.txt#L107) — Keyframe Pulse Glow Animation
- [`css_keyframe_shake`](../libraries/CSS%20Animations%20and%20Mobile%20UI%20Skill%20Library.txt#L130) — Keyframe Error / Damage Shake
- [`css_keyframe_pop_in`](../libraries/CSS%20Animations%20and%20Mobile%20UI%20Skill%20Library.txt#L154) — Pop-In Modal & Badge Animation
- [`css_progress_bar_smooth`](../libraries/CSS%20Animations%20and%20Mobile%20UI%20Skill%20Library.txt#L178) — Smooth Animated DOM Health Bar
- [`create_dom_hud_badge`](../libraries/CSS%20Animations%20and%20Mobile%20UI%20Skill%20Library.txt#L208) — Create Crisp Score/Lives DOM Pill
- [`create_modal_overlay`](../libraries/CSS%20Animations%20and%20Mobile%20UI%20Skill%20Library.txt#L245) — Responsive Centered Modal Overlay
- [`trigger_css_anim_once`](../libraries/CSS%20Animations%20and%20Mobile%20UI%20Skill%20Library.txt#L294) — Replay CSS Keyframe Animation Safely

## Game AI and Pathfinding Skill Library.txt

- [`create_target_memory`](../libraries/Game%20AI%20and%20Pathfinding%20Skill%20Library.txt#L394) — Last-Known Target Position Memory
- [`create_alert_level_tracker`](../libraries/Game%20AI%20and%20Pathfinding%20Skill%20Library.txt#L478) — Escalating Suspicion / Alert Meter

## Game Architecture Skill Library.txt

- [`create_event_emitter`](../libraries/Game%20Architecture%20Skill%20Library.txt#L47) — Pub/Sub Event Emitter
- [`create_entity_manager`](../libraries/Game%20Architecture%20Skill%20Library.txt#L82) — Lightweight Entity List Manager
- [`create_storage_slot`](../libraries/Game%20Architecture%20Skill%20Library.txt#L118) — Safe localStorage Save/Load Helper
- [`create_score_state`](../libraries/Game%20Architecture%20Skill%20Library.txt#L186) — Score, High Score & Lives State
- [`create_id_generator`](../libraries/Game%20Architecture%20Skill%20Library.txt#L214) — Incremental Unique Entity ID
- [`create_pause_toggle`](../libraries/Game%20Architecture%20Skill%20Library.txt#L239) — Pause Toggle Controller
- [`create_action_registry`](../libraries/Game%20Architecture%20Skill%20Library.txt#L265) — Named Command / Action Dispatcher
- [`clone_config`](../libraries/Game%20Architecture%20Skill%20Library.txt#L294) — Safe Shallow Config Merge

## Game Feel and Polish Skill Library.txt

- [`create_screen_shake`](../libraries/Game%20Feel%20and%20Polish%20Skill%20Library.txt#L13) — Decaying Screen Shake
- [`create_hitstop`](../libraries/Game%20Feel%20and%20Polish%20Skill%20Library.txt#L42) — Brief Impact Hitstop Freeze
- [`create_hit_flash`](../libraries/Game%20Feel%20and%20Polish%20Skill%20Library.txt#L98) — White Damage Hit Flash
- [`create_floating_text`](../libraries/Game%20Feel%20and%20Polish%20Skill%20Library.txt#L172) — Floating Score & Damage Popups
- [`create_coyote_time`](../libraries/Game%20Feel%20and%20Polish%20Skill%20Library.txt#L262) — Coyote Time Ledge Grace Timer
- [`create_input_buffer`](../libraries/Game%20Feel%20and%20Polish%20Skill%20Library.txt#L289) — Action Input Buffer Window
- [`ease_out_back`](../libraries/Game%20Feel%20and%20Polish%20Skill%20Library.txt#L316) — Bouncy Overshoot Easing Curve

## Game Loops and Rendering Skill Library.txt

- [`create_raf_loop`](../libraries/Game%20Loops%20and%20Rendering%20Skill%20Library.txt#L12) — requestAnimationFrame Game Loop
- [`screen_to_world`](../libraries/Game%20Loops%20and%20Rendering%20Skill%20Library.txt#L129) — Convert Screen Coordinates to World
- [`apply_camera_transform`](../libraries/Game%20Loops%20and%20Rendering%20Skill%20Library.txt#L150) — Apply Camera Offset to Canvas Context
- [`draw_parallax_band`](../libraries/Game%20Loops%20and%20Rendering%20Skill%20Library.txt#L175) — Horizontal Parallax Background Strip
- [`draw_sprite_frame`](../libraries/Game%20Loops%20and%20Rendering%20Skill%20Library.txt#L234) — Draw Rotated/Flipped Sprite Frame
- [`draw_sorted_layers`](../libraries/Game%20Loops%20and%20Rendering%20Skill%20Library.txt#L261) — Y-Sorted Layer Render Pass

## HTML and Canvas 2D Skill Library.txt

- [`clear_canvas`](../libraries/HTML%20and%20Canvas%202D%20Skill%20Library.txt#L44) — Clear Canvas Background
- [`draw_round_rect`](../libraries/HTML%20and%20Canvas%202D%20Skill%20Library.txt#L70) — Draw Rounded Rectangle
- [`draw_circle`](../libraries/HTML%20and%20Canvas%202D%20Skill%20Library.txt#L100) — Draw Filled/Stroked Circle
- [`draw_line`](../libraries/HTML%20and%20Canvas%202D%20Skill%20Library.txt#L124) — Draw Line Segment
- [`draw_text_outlined`](../libraries/HTML%20and%20Canvas%202D%20Skill%20Library.txt#L153) — Draw Readable Outlined Text
- [`load_image_asset`](../libraries/HTML%20and%20Canvas%202D%20Skill%20Library.txt#L183) — Async Image Loader Helper
- [`create_offscreen_canvas`](../libraries/HTML%20and%20Canvas%202D%20Skill%20Library.txt#L217) — Create Offscreen Canvas Buffer
- [`draw_progress_bar`](../libraries/HTML%20and%20Canvas%202D%20Skill%20Library.txt#L241) — Canvas Progress / Health Bar
- [`bind_canvas_resize`](../libraries/HTML%20and%20Canvas%202D%20Skill%20Library.txt#L271) — Auto-Resize Canvas on Viewport Change

## Input Audio and UI Skill Library.txt

- [`create_touch_button`](../libraries/Input%20Audio%20and%20UI%20Skill%20Library.txt#L125) — Mobile On-Screen Touch Action Button
- [`create_audio_context`](../libraries/Input%20Audio%20and%20UI%20Skill%20Library.txt#L195) — Initialize & Unlock Web Audio Context

## JS Fundamentals and Math Skill Library.txt

- [`clamp_value`](../libraries/JS%20Fundamentals%20and%20Math%20Skill%20Library.txt#L13) — Clamp Number to Range
- [`lerp_value`](../libraries/JS%20Fundamentals%20and%20Math%20Skill%20Library.txt#L35) — Linear Interpolation
- [`safe_number`](../libraries/JS%20Fundamentals%20and%20Math%20Skill%20Library.txt#L56) — Safe Finite Number Guard
- [`vec2_add_sub`](../libraries/JS%20Fundamentals%20and%20Math%20Skill%20Library.txt#L77) — 2D Vector Add and Subtract
- [`vec2_normalize`](../libraries/JS%20Fundamentals%20and%20Math%20Skill%20Library.txt#L97) — Normalize 2D Vector
- [`distance_between`](../libraries/JS%20Fundamentals%20and%20Math%20Skill%20Library.txt#L120) — Euclidean Distance Between Points
- [`random_range`](../libraries/JS%20Fundamentals%20and%20Math%20Skill%20Library.txt#L162) — Random Float and Integer Range
- [`create_timer`](../libraries/JS%20Fundamentals%20and%20Math%20Skill%20Library.txt#L186) — Reusable Countdown Timer
- [`remove_from_array`](../libraries/JS%20Fundamentals%20and%20Math%20Skill%20Library.txt#L220) — Safe Array Item Removal

## Large World and Performance Skill Library.txt

- [`compute_chunk_coords`](../libraries/Large%20World%20and%20Performance%20Skill%20Library.txt#L19) — World Position to Chunk Coordinates
- [`get_active_chunk_keys`](../libraries/Large%20World%20and%20Performance%20Skill%20Library.txt#L51) — Active Chunk Radius Around Center
- [`cull_visible_entities`](../libraries/Large%20World%20and%20Performance%20Skill%20Library.txt#L92) — Viewport Frustum / Bounds Culler
- [`create_entity_counter`](../libraries/Large%20World%20and%20Performance%20Skill%20Library.txt#L325) — Active Entity & Pool Telemetry Counter
- [`compact_in_place`](../libraries/Large%20World%20and%20Performance%20Skill%20Library.txt#L360) — Filter Dead Entities In-Place
- [`wrap_world_coord`](../libraries/Large%20World%20and%20Performance%20Skill%20Library.txt#L398) — Seamless Toroidal World Coordinate Wrap

## Level and Content Authoring Skill Library.txt

- [`parse_ascii_tilemap`](../libraries/Level%20and%20Content%20Authoring%20Skill%20Library.txt#L19) — Parse ASCII Legend Into 2D Tile Grid
- [`validate_level_schema`](../libraries/Level%20and%20Content%20Authoring%20Skill%20Library.txt#L53) — Validate Level Definition Fields
- [`pick_weighted_entry`](../libraries/Level%20and%20Content%20Authoring%20Skill%20Library.txt#L137) — Weighted Random Table Picker
- [`create_level_registry`](../libraries/Level%20and%20Content%20Authoring%20Skill%20Library.txt#L176) — Ordered Level Progression Registry
- [`extract_spawn_markers`](../libraries/Level%20and%20Content%20Authoring%20Skill%20Library.txt#L278) — Extract Spawn & Marker Coordinates From Grid
- [`create_seed_generator`](../libraries/Level%20and%20Content%20Authoring%20Skill%20Library.txt#L323) — Deterministic String-to-Seed PRNG
- [`compute_difficulty_scalar`](../libraries/Level%20and%20Content%20Authoring%20Skill%20Library.txt#L364) — Stage / Wave Difficulty Scaling Curve
- [`check_room_overlap`](../libraries/Level%20and%20Content%20Authoring%20Skill%20Library.txt#L395) — Rectangular Room Clearance Check With Padding

## Mobile Controls and Touch Skill Library.txt

- [`create_action_touch_btn`](../libraries/Mobile%20Controls%20and%20Touch%20Skill%20Library.txt#L84) — Round Multi-Touch Action Button
- [`create_swipe_detector`](../libraries/Mobile%20Controls%20and%20Touch%20Skill%20Library.txt#L143) — Touch Swipe Direction Detector
- [`create_dpad_controls`](../libraries/Mobile%20Controls%20and%20Touch%20Skill%20Library.txt#L245) — Compact 4-Way Touch D-Pad
- [`trigger_haptic_tap`](../libraries/Mobile%20Controls%20and%20Touch%20Skill%20Library.txt#L319) — Safe Mobile Vibration / Haptic Pulse
- [`apply_joystick_deadzone`](../libraries/Mobile%20Controls%20and%20Touch%20Skill%20Library.txt#L346) — Circular Joystick Deadzone Filter
- [`detect_is_touch_device`](../libraries/Mobile%20Controls%20and%20Touch%20Skill%20Library.txt#L371) — Detect Touch-Capable Device
- [`prevent_context_menu`](../libraries/Mobile%20Controls%20and%20Touch%20Skill%20Library.txt#L392) — Disable Long-Press Context Menu on Game Area
- [`unify_move_input`](../libraries/Mobile%20Controls%20and%20Touch%20Skill%20Library.txt#L415) — Unified Keyboard + Mobile Move Vector

## Performance Optimization Skill Library.txt

- [`cull_offscreen_list`](../libraries/Performance%20Optimization%20Skill%20Library.txt#L104) — Viewport Bounds Entity Culler
- [`create_fps_counter`](../libraries/Performance%20Optimization%20Skill%20Library.txt#L134) — Smoothed FPS & Frame Time Readout
- [`throttle_interval`](../libraries/Performance%20Optimization%20Skill%20Library.txt#L190) — Fixed-Interval Task Throttler
- [`compact_dead_items`](../libraries/Performance%20Optimization%20Skill%20Library.txt#L252) — Zero-Allocation In-Place Filter
- [`clamp_max_entities`](../libraries/Performance%20Optimization%20Skill%20Library.txt#L277) — Cap Active Entity Count Safely

## Physics and Collision 2D Skill Library.txt

- [`aabb_overlap`](../libraries/Physics%20and%20Collision%202D%20Skill%20Library.txt#L20) — Axis-Aligned Bounding Box Overlap
- [`point_in_circle`](../libraries/Physics%20and%20Collision%202D%20Skill%20Library.txt#L132) — Point Inside Circle Test
- [`integrate_velocity_drag`](../libraries/Physics%20and%20Collision%202D%20Skill%20Library.txt#L247) — Integrate Velocity With Damping & Gravity
- [`reflect_velocity`](../libraries/Physics%20and%20Collision%202D%20Skill%20Library.txt#L283) — Reflect Velocity Off Surface Normal
- [`create_physics_world_bounds`](../libraries/Physics%20and%20Collision%202D%20Skill%20Library.txt#L316) — Clamp Entity to World Bounds With Bounce

## Platformer 2D Skill Library.txt

- [`apply_variable_jump_cut`](../libraries/Platformer%202D%20Skill%20Library.txt#L92) — Variable Jump Height Release Cut
- [`update_horizontal_accel`](../libraries/Platformer%202D%20Skill%20Library.txt#L163) — Platformer Horizontal Acceleration & Friction
- [`create_checkpoint_system`](../libraries/Platformer%202D%20Skill%20Library.txt#L279) — Respawn Checkpoint Tracker
- [`update_ladder_climb`](../libraries/Platformer%202D%20Skill%20Library.txt#L319) — Ladder Climbing Override
- [`create_xp_leveling`](../libraries/Platformer%202D%20Skill%20Library.txt#L484) — Experience & Level-Up Curve
- [`calculate_rpg_damage`](../libraries/Platformer%202D%20Skill%20Library.txt#L534) — RPG Attack vs Defense Damage Formula
- [`create_shop_transaction`](../libraries/Platformer%202D%20Skill%20Library.txt#L739) — Buy/Sell Shop Transaction Helper
- [`create_loot_table`](../libraries/Platformer%202D%20Skill%20Library.txt#L828) — Roll Loot Drops From Enemy Table

## Procedural Generation and Maps Skill Library (1).txt

- [`compute_4bit_autotile_mask`](../libraries/Procedural%20Generation%20and%20Maps%20Skill%20Library%20%281%29.txt#L178) — Compute 4-Neighbor Cardinal Bitmask
- [`find_walkable_spawn_tile`](../libraries/Procedural%20Generation%20and%20Maps%20Skill%20Library%20%281%29.txt#L210) — Find Random Walkable Grid Coordinate
- [`serialize_grid_map`](../libraries/Procedural%20Generation%20and%20Maps%20Skill%20Library%20%281%29.txt#L247) — Serialize & Deserialize 2D Grid Map
- [`carve_room_on_grid`](../libraries/Procedural%20Generation%20and%20Maps%20Skill%20Library%20%281%29.txt#L323) — Carve Rectangular Room Into Tile Grid
- [`blend_height_moisture_biome`](../libraries/Procedural%20Generation%20and%20Maps%20Skill%20Library%20%281%29.txt#L404) — Elevation & Moisture Biome Classifier

## Puzzle and Grid Games Skill Library.txt

- [`swap_grid_cells`](../libraries/Puzzle%20and%20Grid%20Games%20Skill%20Library.txt#L18) — Swap Two Adjacent Grid Cells
- [`rotate_matrix_cw`](../libraries/Puzzle%20and%20Grid%20Games%20Skill%20Library.txt#L151) — Rotate 2D Piece Matrix 90 Degrees Clockwise
- [`count_grid_neighbors_matching`](../libraries/Puzzle%20and%20Grid%20Games%20Skill%20Library.txt#L305) — Count 8-Way Matching Neighbors
- [`check_grid_win_pattern`](../libraries/Puzzle%20and%20Grid%20Games%20Skill%20Library.txt#L384) — Check All Goal Cells Covered

## Racing and Sports 2D Skill Library.txt

- [`get_surface_modifier`](../libraries/Racing%20and%20Sports%202D%20Skill%20Library.txt#L100) — Track Surface Friction & Speed Multiplier
- [`compute_paddle_deflection`](../libraries/Racing%20and%20Sports%202D%20Skill%20Library.txt#L281) — Pong/Breakout Paddle Bounce Angle
- [`check_goal_scored`](../libraries/Racing%20and%20Sports%202D%20Skill%20Library.txt#L314) — Sports Goal Zone Detection
- [`create_match_timer`](../libraries/Racing%20and%20Sports%202D%20Skill%20Library.txt#L348) — Sports Match Countdown Clock

## Shooter and Arcade Skill Library.txt

- [`check_hit_invulnerability`](../libraries/Shooter%20and%20Arcade%20Skill%20Library.txt#L186) — Hurtbox Invulnerability Frames (i-frames)
- [`create_combo_multiplier`](../libraries/Shooter%20and%20Arcade%20Skill%20Library.txt#L270) — Score Combo Multiplier With Decay
- [`create_powerup_timer`](../libraries/Shooter%20and%20Arcade%20Skill%20Library.txt#L357) — Active Power-Up Effect Timer
- [`update_screen_wrap`](../libraries/Shooter%20and%20Arcade%20Skill%20Library.txt#L397) — Asteroids-Style Screen Edge Wrapping

## skills_basic_medium.txt

- [`create_variable`](../libraries/skills_basic_medium.txt#L4235) — Store and update a value
- [`check_data_type`](../libraries/skills_basic_medium.txt#L4293) — Identify a data type
- [`create_function`](../libraries/skills_basic_medium.txt#L4351) — Define a function with parameters and a return value
- [`use_condition`](../libraries/skills_basic_medium.txt#L4407) — Branch with if and else
- [`repeat_times`](../libraries/skills_basic_medium.txt#L4465) — Repeat an action with a for loop
- [`loop_while`](../libraries/skills_basic_medium.txt#L4523) — Repeat while a condition holds
- [`manage_array`](../libraries/skills_basic_medium.txt#L4581) — Add and remove array items
- [`transform_array`](../libraries/skills_basic_medium.txt#L4641) — Filter and map a list
- [`create_entity_object`](../libraries/skills_basic_medium.txt#L4696) — Group data in an object
- [`create_class`](../libraries/skills_basic_medium.txt#L4751) — Define a class
- [`clamp_number`](../libraries/skills_basic_medium.txt#L4807) — Keep a number inside a range
- [`random_in_range`](../libraries/skills_basic_medium.txt#L4863) — Pick a random whole number
- [`calculate_distance`](../libraries/skills_basic_medium.txt#L4919) — Measure distance between two points
- [`interpolate_value`](../libraries/skills_basic_medium.txt#L4974) — Blend between two numbers
- [`start_html_document`](../libraries/skills_basic_medium.txt#L5029) — Start an HTML file
- [`create_element`](../libraries/skills_basic_medium.txt#L5094) — Create and attach an element
- [`create_html_button`](../libraries/skills_basic_medium.txt#L5153) — Create a button
- [`set_element_style`](../libraries/skills_basic_medium.txt#L5214) — Change CSS properties
- [`position_element`](../libraries/skills_basic_medium.txt#L5272) — Place an element at coordinates
- [`create_flex_layout`](../libraries/skills_basic_medium.txt#L5328) — Arrange children with flexbox
- [`create_text_input`](../libraries/skills_basic_medium.txt#L5384) — Create a labelled text field
- [`wait_delay`](../libraries/skills_basic_medium.txt#L5443) — Pause with a promise
- [`parse_json_safely`](../libraries/skills_basic_medium.txt#L5498) — Parse JSON without crashing
- [`clone_data`](../libraries/skills_basic_medium.txt#L5555) — Copy nested data
- [`format_time`](../libraries/skills_basic_medium.txt#L5613) — Format seconds as minutes and seconds
- [`initialize_canvas`](../libraries/skills_basic_medium.txt#L5669) — Set up a sharp canvas
- [`clear_canvas`](../libraries/skills_basic_medium.txt#L5733) — Clear or fill the background
- [`create_rectangle`](../libraries/skills_basic_medium.txt#L5791) — Draw a filled rectangle
- [`create_circle`](../libraries/skills_basic_medium.txt#L5849) — Draw a filled circle
- [`draw_line`](../libraries/skills_basic_medium.txt#L5909) — Draw a straight line
- [`draw_text`](../libraries/skills_basic_medium.txt#L5971) — Draw text
- [`draw_eyes`](../libraries/skills_basic_medium.txt#L6032) — Draw a pair of eyes
- [`draw_mouth`](../libraries/skills_basic_medium.txt#L6092) — Draw a smiling or sad mouth
- [`update_object_position`](../libraries/skills_basic_medium.txt#L6154) — Move by velocity
- [`keep_inside_bounds`](../libraries/skills_basic_medium.txt#L6211) — Keep an object on screen
- [`detect_keyboard_input`](../libraries/skills_basic_medium.txt#L6268) — Track held keys
- [`get_pointer_position`](../libraries/skills_basic_medium.txt#L6330) — Read pointer coordinates
- [`detect_mouse_click`](../libraries/skills_basic_medium.txt#L6386) — Respond to clicks and taps
- [`point_in_rectangle`](../libraries/skills_basic_medium.txt#L6447) — Test whether a point is in a box
- [`create_panel`](../libraries/skills_basic_medium.txt#L6503) — Create a titled panel
- [`create_progress_bar`](../libraries/skills_basic_medium.txt#L6560) — Show progress
- [`create_slider`](../libraries/skills_basic_medium.txt#L6620) — Create a range slider
- [`implement_stack`](../libraries/skills_basic_medium.txt#L6684) — Last in, first out stack
- [`sort_by_property`](../libraries/skills_basic_medium.txt#L6741) — Sort objects by a number
- [`validate_number`](../libraries/skills_basic_medium.txt#L6796) — Reject bad numeric input
- [`assert_condition`](../libraries/skills_basic_medium.txt#L6854) — Write an assertion

## skills_open_world.txt

- [`adjust_color_brightness`](../libraries/skills_open_world.txt#L88) — Adjust Hex Color Brightness
- [`draw_dashed_line`](../libraries/skills_open_world.txt#L124) — Draw Dashed Line Segment
- [`draw_vehicle_body`](../libraries/skills_open_world.txt#L157) — Draw Top-Down Vehicle Chassis
- [`draw_vehicle_wheel`](../libraries/skills_open_world.txt#L191) — Draw Vehicle Wheel
- [`draw_topdown_pedestrian`](../libraries/skills_open_world.txt#L266) — Draw Top-Down Pedestrian
- [`draw_police_lightbar`](../libraries/skills_open_world.txt#L306) — Draw Flashing Police Lightbar
- [`sort_render_layers`](../libraries/skills_open_world.txt#L341) — Sort Entities by Render Layer
- [`create_city_tile`](../libraries/skills_open_world.txt#L373) — Create City Map Tile
- [`get_city_tile_at`](../libraries/skills_open_world.txt#L451) — Lookup City Tile at World Coordinate
- [`draw_city_tile`](../libraries/skills_open_world.txt#L483) — Render Single City Tile
- [`create_entity_id`](../libraries/skills_open_world.txt#L608) — Generate Unique Entity Identifier
- [`create_gta_player`](../libraries/skills_open_world.txt#L639) — Create GTA Player Entity
- [`create_vehicle_entity`](../libraries/skills_open_world.txt#L711) — Create Vehicle Entity
- [`create_pedestrian_npc`](../libraries/skills_open_world.txt#L931) — Create Pedestrian NPC Entity
- [`create_police_unit`](../libraries/skills_open_world.txt#L966) — Create Police NPC Unit
- [`create_wanted_state`](../libraries/skills_open_world.txt#L1000) — Create Wanted Level State
- [`create_mission_record`](../libraries/skills_open_world.txt#L1210) — Create Mission Objective Record
- [`draw_wanted_stars_hud`](../libraries/skills_open_world.txt#L1280) — Draw Wanted Level Stars HUD
- [`draw_money_hud`](../libraries/skills_open_world.txt#L1313) — Draw Money Counter HUD

## Strategy and Tower Defense Skill Library.txt

- [`can_place_tower_on_tile`](../libraries/Strategy%20and%20Tower%20Defense%20Skill%20Library.txt#L18) — Validate Tower Grid Placement
- [`occupy_grid_tile`](../libraries/Strategy%20and%20Tower%20Defense%20Skill%20Library.txt#L49) — Occupy or Clear Grid Tile
- [`rotate_turret_toward`](../libraries/Strategy%20and%20Tower%20Defense%20Skill%20Library.txt#L123) — Smooth Turret Aim Rotation
- [`apply_splash_damage`](../libraries/Strategy%20and%20Tower%20Defense%20Skill%20Library.txt#L241) — Area-of-Effect Splash Damage
- [`create_resource_economy`](../libraries/Strategy%20and%20Tower%20Defense%20Skill%20Library.txt#L279) — Strategy Resource Harvester & Wallet
- [`upgrade_tower_stats`](../libraries/Strategy%20and%20Tower%20Defense%20Skill%20Library.txt#L364) — Upgrade Tower Level & Stats

## UI Polish and Transitions Skill Library.txt

- [`create_score_ticker`](../libraries/UI%20Polish%20and%20Transitions%20Skill%20Library.txt#L76) — Animated Rolling Score Counter
- [`create_toast_banner`](../libraries/UI%20Polish%20and%20Transitions%20Skill%20Library.txt#L170) — Timed Notification Toast Banner
- [`create_screen_fade`](../libraries/UI%20Polish%20and%20Transitions%20Skill%20Library.txt#L286) — Screen Fade-In / Fade-Out Controller
- [`hit_test_button_rect`](../libraries/UI%20Polish%20and%20Transitions%20Skill%20Library.txt#L349) — Canvas Button Hover & Click Hit-Test
- [`draw_ui_button`](../libraries/UI%20Polish%20and%20Transitions%20Skill%20Library.txt#L380) — Styled Interactive Canvas Button
- [`compute_hud_scale`](../libraries/UI%20Polish%20and%20Transitions%20Skill%20Library.txt#L423) — Responsive HUD Scale Factor
- [`draw_pause_dim_panel`](../libraries/UI%20Polish%20and%20Transitions%20Skill%20Library.txt#L455) — Modal Dim Backdrop & Centered Card

## Visual Polish and Juice Skill Library.txt

- [`create_hitstop_freeze`](../libraries/Visual%20Polish%20and%20Juice%20Skill%20Library.txt#L19) — Impact Hitstop Freeze Timer
- [`create_hit_flash`](../libraries/Visual%20Polish%20and%20Juice%20Skill%20Library.txt#L105) — Damage Hit Flash Timer
- [`ease_cubic_inout`](../libraries/Visual%20Polish%20and%20Juice%20Skill%20Library.txt#L140) — Smooth Cubic Ease-In-Out Curve
- [`add_micro_shake`](../libraries/Visual%20Polish%20and%20Juice%20Skill%20Library.txt#L171) — Decaying Micro Screen Shake
- [`spawn_dust_puffs`](../libraries/Visual%20Polish%20and%20Juice%20Skill%20Library.txt#L278) — Spawn Ground & Movement Dust Puffs
- [`draw_contact_shadow`](../libraries/Visual%20Polish%20and%20Juice%20Skill%20Library.txt#L320) — Draw Grounded Contact Shadow Ellipse
- [`draw_outlined_rect`](../libraries/Visual%20Polish%20and%20Juice%20Skill%20Library.txt#L355) — Draw Crisp Outlined Shape With Highlight
- [`pulse_sine_value`](../libraries/Visual%20Polish%20and%20Juice%20Skill%20Library.txt#L398) — Smooth Oscillating Sine Pulse
