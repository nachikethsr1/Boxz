# Medium skills

Skills marked INTERMEDIATE or MEDIUM in their source.

167 source-qualified entries. These are navigation indexes, not executable copies.
Levels are source labels, not independent assessments of difficulty or safety.

Regenerate with `python tools/index_text_skills.py`.

## 2D Lighting and Atmosphere Skill Library.txt

- [`create_darkness_layer`](../libraries/2D%20Lighting%20and%20Atmosphere%20Skill%20Library.txt#L19) — Offscreen Darkness & Light Cutout Layer
- [`draw_flashlight_cone`](../libraries/2D%20Lighting%20and%20Atmosphere%20Skill%20Library.txt#L77) — Directional Flashlight / Headlight Beam
- [`compute_day_night_tint`](../libraries/2D%20Lighting%20and%20Atmosphere%20Skill%20Library.txt#L154) — Day-Night Cycle Ambient Color
- [`create_weather_system`](../libraries/2D%20Lighting%20and%20Atmosphere%20Skill%20Library.txt#L235) — Weather Particle Emitter (Rain, Snow, Embers)

## 2D Physics and Collision Skill Library.txt

- [`aabb_push_out`](../libraries/2D%20Physics%20and%20Collision%20Skill%20Library.txt#L36) — AABB Minimum Separation Push-Out
- [`circle_bounce_resolve`](../libraries/2D%20Physics%20and%20Collision%20Skill%20Library.txt#L94) — Circle vs Circle Elastic Bounce
- [`circle_vs_rect`](../libraries/2D%20Physics%20and%20Collision%20Skill%20Library.txt#L130) — Circle vs Rectangle Overlap
- [`substep_movement`](../libraries/2D%20Physics%20and%20Collision%20Skill%20Library.txt#L214) — Sub-Stepped Anti-Tunneling Motion
- [`resolve_platform_landing`](../libraries/2D%20Physics%20and%20Collision%20Skill%20Library.txt#L273) — One-Way Platform Top Landing

## 2d_rendering_and_vfx_skill_library.txt

- [`screen_to_world`](../libraries/2d_rendering_and_vfx_skill_library.txt#L55) — Convert Screen Coordinates to World Coordinates
- [`create_screen_shake`](../libraries/2d_rendering_and_vfx_skill_library.txt#L88) — Screen Shake Decay Controller
- [`draw_parallax_layer`](../libraries/2d_rendering_and_vfx_skill_library.txt#L131) — Draw Infinite Horizontal Parallax Layer
- [`create_sprite_animator`](../libraries/2d_rendering_and_vfx_skill_library.txt#L209) — Named State Sprite Animator
- [`draw_floating_text`](../libraries/2d_rendering_and_vfx_skill_library.txt#L430) — Floating Damage / Score Popup
- [`draw_radial_glow`](../libraries/2d_rendering_and_vfx_skill_library.txt#L483) — Additive Radial Glow Effect
- [`draw_motion_trail`](../libraries/2d_rendering_and_vfx_skill_library.txt#L521) — Draw Tapered Motion Trail
- [`draw_line_of_sight_cone`](../libraries/2d_rendering_and_vfx_skill_library.txt#L851) — Draw Translucent Vision Cone
- [`draw_progress_arc`](../libraries/2d_rendering_and_vfx_skill_library.txt#L887) — Draw Circular Cooldown / Progress Ring

## AI and Game Logic Skill Library.txt

- [`ai_bfs_grid_path`](../libraries/AI%20and%20Game%20Logic%20Skill%20Library.txt#L123) — Shortest 4-Way Grid Path (BFS)
- [`create_wave_spawner`](../libraries/AI%20and%20Game%20Logic%20Skill%20Library.txt#L171) — Progressive Enemy Wave Spawner

## Architecture Testing and Optimization Skill Library.txt

- [`create_game_state_machine`](../libraries/Architecture%20Testing%20and%20Optimization%20Skill%20Library.txt#L18) — Finite Game State Machine With Lifecycle Hooks
- [`create_object_pool`](../libraries/Architecture%20Testing%20and%20Optimization%20Skill%20Library.txt#L170) — Reusable Object Pool for Hot Entities
- [`create_arch_command_history`](../libraries/Architecture%20Testing%20and%20Optimization%20Skill%20Library.txt#L395) — Undo/Redo Command Stack

## Complex Entities and Systems Skill Library.txt

- [`create_crafting_station`](../libraries/Complex%20Entities%20and%20Systems%20Skill%20Library.txt#L57) — Recipe-Based Item Crafting System
- [`create_upgrade_tree`](../libraries/Complex%20Entities%20and%20Systems%20Skill%20Library.txt#L118) — Tiered Skill & Upgrade Node Unlock Manager
- [`create_encounter_director`](../libraries/Complex%20Entities%20and%20Systems%20Skill%20Library.txt#L163) — Paced Encounter & Threat Director
- [`create_quest_chain`](../libraries/Complex%20Entities%20and%20Systems%20Skill%20Library.txt#L380) — Sequential Quest Step Chain

## core_engine_and_math_skill_library.txt

- [`vec2_dot`](../libraries/core_engine_and_math_skill_library.txt#L200) — 2D Vector Dot Product
- [`vec2_perp`](../libraries/core_engine_and_math_skill_library.txt#L229) — 2D Perpendicular Vector
- [`vec2_rotate`](../libraries/core_engine_and_math_skill_library.txt#L259) — Rotate 2D Vector by Angle
- [`wrap_angle`](../libraries/core_engine_and_math_skill_library.txt#L382) — Wrap Angle to [-PI, PI]
- [`lerp_angle`](../libraries/core_engine_and_math_skill_library.txt#L411) — Smoothly Interpolate Between Angles
- [`smoothstep`](../libraries/core_engine_and_math_skill_library.txt#L441) — Smoothstep Interpolation
- [`seeded_rng_range`](../libraries/core_engine_and_math_skill_library.txt#L588) — Seeded Random Float in Range
- [`create_time_scaler`](../libraries/core_engine_and_math_skill_library.txt#L712) — Hitstop and Slow-Motion Controller
- [`create_command_history`](../libraries/core_engine_and_math_skill_library.txt#L863) — Undo/Redo Command Stack
- [`create_weighted_picker`](../libraries/core_engine_and_math_skill_library.txt#L916) — Weighted Random Selection
- [`create_ring_buffer`](../libraries/core_engine_and_math_skill_library.txt#L961) — Fixed-Size Ring Buffer

## Game AI and Pathfinding Skill Library.txt

- [`steering_seek_arrive`](../libraries/Game%20AI%20and%20Pathfinding%20Skill%20Library.txt#L18) — Steering Seek With Arrival Slowdown
- [`steering_separation`](../libraries/Game%20AI%20and%20Pathfinding%20Skill%20Library.txt#L59) — Crowd Separation Steering Force
- [`bfs_shortest_grid_path`](../libraries/Game%20AI%20and%20Pathfinding%20Skill%20Library.txt#L160) — Breadth-First Shortest Grid Path
- [`check_line_of_sight_grid`](../libraries/Game%20AI%20and%20Pathfinding%20Skill%20Library.txt#L358) — Grid Line-of-Sight Ray March
- [`steer_avoid_circle_obstacles`](../libraries/Game%20AI%20and%20Pathfinding%20Skill%20Library.txt#L434) — Whisker Obstacle Avoidance Steering

## Game Architecture Skill Library.txt

- [`create_fsm`](../libraries/Game%20Architecture%20Skill%20Library.txt#L12) — Finite State Machine
- [`create_scene_stack`](../libraries/Game%20Architecture%20Skill%20Library.txt#L153) — Overlay Scene Stack

## Game Feel and Polish Skill Library.txt

- [`create_squash_spring`](../libraries/Game%20Feel%20and%20Polish%20Skill%20Library.txt#L68) — Squash & Stretch Scale Spring
- [`create_particle_burst`](../libraries/Game%20Feel%20and%20Polish%20Skill%20Library.txt#L125) — Radial Particle Burst Manager
- [`play_sfx_tone`](../libraries/Game%20Feel%20and%20Polish%20Skill%20Library.txt#L216) — Zero-Asset Web Audio SFX Synthesizer

## Game Loops and Rendering Skill Library.txt

- [`create_fixed_timestep`](../libraries/Game%20Loops%20and%20Rendering%20Skill%20Library.txt#L57) — Fixed-Timestep Accumulator
- [`create_camera_2d`](../libraries/Game%20Loops%20and%20Rendering%20Skill%20Library.txt#L92) — 2D Follow Camera With World Bounds
- [`create_sprite_animator`](../libraries/Game%20Loops%20and%20Rendering%20Skill%20Library.txt#L201) — Frame-Based Sprite Sheet Animator
- [`draw_tilemap_culled`](../libraries/Game%20Loops%20and%20Rendering%20Skill%20Library.txt#L283) — Viewport-Culled 2D Tilemap Renderer

## HTML and Canvas 2D Skill Library.txt

- [`setup_hidpi_canvas`](../libraries/HTML%20and%20Canvas%202D%20Skill%20Library.txt#L12) — Responsive High-DPI Canvas Setup

## Input Audio and UI Skill Library.txt

- [`create_input_mapper`](../libraries/Input%20Audio%20and%20UI%20Skill%20Library.txt#L18) — Unified Action Input Mapper
- [`read_gamepad_state`](../libraries/Input%20Audio%20and%20UI%20Skill%20Library.txt#L86) — Poll Connected Gamepad Input
- [`play_tone_sfx`](../libraries/Input%20Audio%20and%20UI%20Skill%20Library.txt#L237) — Procedural Sound Effect Oscillator
- [`play_noise_burst`](../libraries/Input%20Audio%20and%20UI%20Skill%20Library.txt#L279) — Procedural Explosion / Impact Noise

## JS Fundamentals and Math Skill Library.txt

- [`wrap_angle_diff`](../libraries/JS%20Fundamentals%20and%20Math%20Skill%20Library.txt#L141) — Shortest Signed Angle Difference

## Large World and Performance Skill Library.txt

- [`create_static_layer_cache`](../libraries/Large%20World%20and%20Performance%20Skill%20Library.txt#L135) — Offscreen Static Terrain / Map Cache
- [`create_fixed_loop_runner`](../libraries/Large%20World%20and%20Performance%20Skill%20Library.txt#L180) — Fixed-Timestep Accumulator Loop
- [`batch_rects_by_color`](../libraries/Large%20World%20and%20Performance%20Skill%20Library.txt#L230) — Group Rectangles by Color for Batch Draw
- [`create_budgeted_queue`](../libraries/Large%20World%20and%20Performance%20Skill%20Library.txt#L275) — Time-Sliced Work Queue per Frame

## Level and Content Authoring Skill Library.txt

- [`build_wave_schedule`](../libraries/Level%20and%20Content%20Authoring%20Skill%20Library.txt#L96) — Expand Wave Spec Into Timed Spawn Entries
- [`carve_corridor_l`](../libraries/Level%20and%20Content%20Authoring%20Skill%20Library.txt#L231) — Carve L-Shaped Corridor Between Two Points

## Mobile Controls and Touch Skill Library.txt

- [`create_virtual_joystick`](../libraries/Mobile%20Controls%20and%20Touch%20Skill%20Library.txt#L13) — Multi-Touch Virtual Thumb Joystick
- [`create_pointer_tracker`](../libraries/Mobile%20Controls%20and%20Touch%20Skill%20Library.txt#L194) — Multi-Touch Pointer Map Tracker

## Performance Optimization Skill Library.txt

- [`create_object_pool`](../libraries/Performance%20Optimization%20Skill%20Library.txt#L12) — Reusable Entity Object Pool
- [`create_static_cache`](../libraries/Performance%20Optimization%20Skill%20Library.txt#L160) — Offscreen Static Layer Cache
- [`batch_fill_rects`](../libraries/Performance%20Optimization%20Skill%20Library.txt#L219) — Color-Batched Rectangle Renderer
- [`budget_queue_flush`](../libraries/Performance%20Optimization%20Skill%20Library.txt#L299) — Per-Frame Task Budget Queue

## Physics and Collision 2D Skill Library.txt

- [`aabb_mtv`](../libraries/Physics%20and%20Collision%202D%20Skill%20Library.txt#L52) — AABB Minimum Translation Vector
- [`circle_circle_resolve`](../libraries/Physics%20and%20Collision%202D%20Skill%20Library.txt#L89) — Resolve Circle vs Circle Collision
- [`line_segment_intersect`](../libraries/Physics%20and%20Collision%202D%20Skill%20Library.txt#L162) — Line Segment Intersection Point

## Platformer 2D Skill Library.txt

- [`create_coyote_timer`](../libraries/Platformer%202D%20Skill%20Library.txt#L18) — Coyote Time Jump Grace Window
- [`create_jump_buffer`](../libraries/Platformer%202D%20Skill%20Library.txt#L55) — Jump Input Buffer
- [`update_wall_slide_jump`](../libraries/Platformer%202D%20Skill%20Library.txt#L123) — Wall Slide & Wall Jump
- [`resolve_one_way_platform`](../libraries/Platformer%202D%20Skill%20Library.txt#L203) — One-Way Jump-Through Platform
- [`update_moving_platform`](../libraries/Platformer%202D%20Skill%20Library.txt#L241) — Moving Patrol Platform With Carry Delta
- [`create_dash_ability`](../libraries/Platformer%202D%20Skill%20Library.txt#L351) — Short Burst Air/Ground Dash
- [`create_inventory`](../libraries/Platformer%202D%20Skill%20Library.txt#L435) — Stackable Slot Inventory
- [`create_status_effects`](../libraries/Platformer%202D%20Skill%20Library.txt#L569) — Timed Buff & Debuff Manager
- [`create_equipment_stats`](../libraries/Platformer%202D%20Skill%20Library.txt#L615) — Compute Total Stats With Equipment
- [`create_dialogue_runner`](../libraries/Platformer%202D%20Skill%20Library.txt#L655) — Branching Dialogue Node Runner
- [`create_quest_tracker`](../libraries/Platformer%202D%20Skill%20Library.txt#L695) — Multi-Step Quest Objective Tracker
- [`create_turn_queue`](../libraries/Platformer%202D%20Skill%20Library.txt#L781) — Turn-Based Combat Order Queue

## Procedural Generation and Maps Skill Library (1).txt

- [`step_cellular_automata`](../libraries/Procedural%20Generation%20and%20Maps%20Skill%20Library%20%281%29.txt#L85) — Cellular Automata Cave Smoothing Step
- [`value_noise_2d`](../libraries/Procedural%20Generation%20and%20Maps%20Skill%20Library%20%281%29.txt#L129) — Smooth 2D Value Noise Generator
- [`place_poisson_points`](../libraries/Procedural%20Generation%20and%20Maps%20Skill%20Library%20%281%29.txt#L282) — Spaced Random Point Placement (Jittered Grid)
- [`flood_count_region`](../libraries/Procedural%20Generation%20and%20Maps%20Skill%20Library%20%281%29.txt#L359) — Measure Connected Walkable Area Size

## Puzzle and Grid Games Skill Library.txt

- [`find_match3_runs`](../libraries/Puzzle%20and%20Grid%20Games%20Skill%20Library.txt#L51) — Detect Horizontal & Vertical Match-3 Runs
- [`collapse_grid_gravity`](../libraries/Puzzle%20and%20Grid%20Games%20Skill%20Library.txt#L102) — Collapse Empty Grid Cells & Refill
- [`check_piece_fit`](../libraries/Puzzle%20and%20Grid%20Games%20Skill%20Library.txt#L187) — Test Falling Piece Collision Against Board
- [`clear_full_board_lines`](../libraries/Puzzle%20and%20Grid%20Games%20Skill%20Library.txt#L225) — Clear Full Rows & Shift Above Down
- [`try_sokoban_push`](../libraries/Puzzle%20and%20Grid%20Games%20Skill%20Library.txt#L265) — Sokoban Crate Pushing Logic
- [`slide_merge_2048_row`](../libraries/Puzzle%20and%20Grid%20Games%20Skill%20Library.txt#L341) — Slide & Merge Single 2048 Row Left

## Racing and Sports 2D Skill Library.txt

- [`apply_car_thrust_steer`](../libraries/Racing%20and%20Sports%202D%20Skill%20Library.txt#L57) — Top-Down Car Thrust & Steering
- [`create_lap_tracker`](../libraries/Racing%20and%20Sports%202D%20Skill%20Library.txt#L141) — Ordered Checkpoint & Lap Counter
- [`compute_rubber_band_speed`](../libraries/Racing%20and%20Sports%202D%20Skill%20Library.txt#L183) — AI Rubber-Banding Speed Adjustment
- [`steer_ai_racing_line`](../libraries/Racing%20and%20Sports%202D%20Skill%20Library.txt#L213) — Follow Racing Line Waypoints
- [`apply_ball_spin_magnus`](../libraries/Racing%20and%20Sports%202D%20Skill%20Library.txt#L244) — Apply Ball Curve / Spin (Magnus Effect)

## Shooter and Arcade Skill Library.txt

- [`spawn_spread_bullets`](../libraries/Shooter%20and%20Arcade%20Skill%20Library.txt#L18) — Spawn Fan / Spread Bullet Pattern
- [`spawn_radial_burst`](../libraries/Shooter%20and%20Arcade%20Skill%20Library.txt#L58) — Spawn 360-Degree Radial Bullet Ring
- [`create_weapon_fire_control`](../libraries/Shooter%20and%20Arcade%20Skill%20Library.txt#L134) — Weapon Fire Rate, Ammo & Reload Controller
- [`create_wave_spawner`](../libraries/Shooter%20and%20Arcade%20Skill%20Library.txt#L225) — Progressive Arcade Wave Spawner

## skills_basic_medium.txt

- [`create_grid_layout`](../libraries/skills_basic_medium.txt#L6910) — Build a responsive grid
- [`debounce_calls`](../libraries/skills_basic_medium.txt#L6970) — Delay a call until activity stops
- [`throttle_calls`](../libraries/skills_basic_medium.txt#L7032) — Limit how often a function runs
- [`fetch_json`](../libraries/skills_basic_medium.txt#L7098) — Load JSON from a URL
- [`save_local_data`](../libraries/skills_basic_medium.txt#L7156) — Save and load progress
- [`create_polygon`](../libraries/skills_basic_medium.txt#L7220) — Draw a polygon
- [`rotate_drawing`](../libraries/skills_basic_medium.txt#L7282) — Draw something rotated
- [`create_character`](../libraries/skills_basic_medium.txt#L7343) — Compose a character from shapes
- [`create_sprite_animation`](../libraries/skills_basic_medium.txt#L7406) — Pick the current animation frame
- [`draw_sprite_frame`](../libraries/skills_basic_medium.txt#L7461) — Draw one sprite sheet frame
- [`create_game_loop`](../libraries/skills_basic_medium.txt#L7518) — Run update and render every frame
- [`follow_target`](../libraries/skills_basic_medium.txt#L7588) — Move toward a target
- [`rectangle_collision`](../libraries/skills_basic_medium.txt#L7651) — Detect overlapping boxes
- [`circle_collision`](../libraries/skills_basic_medium.txt#L7707) — Detect overlapping circles
- [`implement_gravity`](../libraries/skills_basic_medium.txt#L7762) — Apply gravity and ground contact
- [`make_jump`](../libraries/skills_basic_medium.txt#L7821) — Jump from the ground
- [`create_health_system`](../libraries/skills_basic_medium.txt#L7880) — Track health, damage and healing
- [`create_health_bar`](../libraries/skills_basic_medium.txt#L7943) — Draw a health bar
- [`create_camera_follow`](../libraries/skills_basic_medium.txt#L8003) — Follow a target with a camera
- [`create_particle_effect`](../libraries/skills_basic_medium.txt#L8061) — Create and update particles
- [`create_cooldown`](../libraries/skills_basic_medium.txt#L8122) — Limit action rate with a cooldown
- [`read_movement_direction`](../libraries/skills_basic_medium.txt#L8184) — Turn keys into a direction
- [`implement_dragging`](../libraries/skills_basic_medium.txt#L8243) — Drag a canvas object
- [`create_virtual_joystick`](../libraries/skills_basic_medium.txt#L8317) — Compute joystick direction
- [`detect_swipe`](../libraries/skills_basic_medium.txt#L8375) — Recognize swipe direction
- [`create_modal_dialog`](../libraries/skills_basic_medium.txt#L8433) — Create a dialog
- [`render_list`](../libraries/skills_basic_medium.txt#L8496) — Render data as a list
- [`button_state_management`](../libraries/skills_basic_medium.txt#L8555) — Enable or disable a button
- [`switch_screens`](../libraries/skills_basic_medium.txt#L8612) — Switch between screens
- [`show_notification`](../libraries/skills_basic_medium.txt#L8671) — Show a temporary message
- [`implement_queue`](../libraries/skills_basic_medium.txt#L8731) — First in, first out queue
- [`binary_search`](../libraries/skills_basic_medium.txt#L8797) — Search a sorted array
- [`shuffle_array`](../libraries/skills_basic_medium.txt#L8859) — Shuffle fairly
- [`create_grid`](../libraries/skills_basic_medium.txt#L8919) — Make a 2D grid
- [`get_grid_neighbors`](../libraries/skills_basic_medium.txt#L8975) — List neighbouring cells
- [`create_patrol`](../libraries/skills_basic_medium.txt#L9032) — Patrol between waypoints
- [`create_wandering`](../libraries/skills_basic_medium.txt#L9092) — Wander randomly
- [`flee_from_threat`](../libraries/skills_basic_medium.txt#L9154) — Flee from a threat
- [`run_unit_tests`](../libraries/skills_basic_medium.txt#L9214) — Run a small test set
- [`measure_performance`](../libraries/skills_basic_medium.txt#L9273) — Time a function
- [`show_fps_counter`](../libraries/skills_basic_medium.txt#L9330) — Count frames per second

## skills_open_world.txt

- [`render_vehicle_sprite`](../libraries/skills_open_world.txt#L224) — Render Complete Vehicle Sprite
- [`draw_building_25d`](../libraries/skills_open_world.txt#L524) — Draw Pseudo-3D Parallax Building
- [`extract_building_colliders`](../libraries/skills_open_world.txt#L559) — Extract Building Entities From City Grid
- [`move_player_topdown`](../libraries/skills_open_world.txt#L677) — Move On-Foot Player Top-Down
- [`apply_vehicle_acceleration`](../libraries/skills_open_world.txt#L755) — Apply Vehicle Throttle & Friction
- [`apply_vehicle_steering`](../libraries/skills_open_world.txt#L789) — Apply Vehicle Steering
- [`move_vehicle_heading`](../libraries/skills_open_world.txt#L821) — Move Vehicle Along Heading
- [`enter_nearby_vehicle`](../libraries/skills_open_world.txt#L851) — Enter Nearest Unoccupied Vehicle
- [`exit_current_vehicle`](../libraries/skills_open_world.txt#L892) — Exit Current Vehicle
- [`add_wanted_heat`](../libraries/skills_open_world.txt#L1029) — Increase Wanted Level Heat
- [`update_wanted_decay`](../libraries/skills_open_world.txt#L1062) — Decay Wanted Level Over Time
- [`update_traffic_cruise`](../libraries/skills_open_world.txt#L1138) — Cruise Traffic Vehicle on Lane
- [`resolve_circle_vs_rect`](../libraries/skills_open_world.txt#L1171) — Resolve Circle vs Building Collision
- [`check_mission_completion`](../libraries/skills_open_world.txt#L1244) — Check Mission Objective Completion

## Strategy and Tower Defense Skill Library.txt

- [`select_tower_target`](../libraries/Strategy%20and%20Tower%20Defense%20Skill%20Library.txt#L80) — Priority Tower Target Selector
- [`follow_lane_waypoints`](../libraries/Strategy%20and%20Tower%20Defense%20Skill%20Library.txt#L197) — Advance Creep Along Lane Waypoints
- [`update_fog_of_war`](../libraries/Strategy%20and%20Tower%20Defense%20Skill%20Library.txt#L318) — Reveal Tile Fog of War Radius

## UI Polish and Transitions Skill Library.txt

- [`create_smooth_bar`](../libraries/UI%20Polish%20and%20Transitions%20Skill%20Library.txt#L18) — Lagging Delayed Health / Energy Bar
- [`draw_damage_directional_arc`](../libraries/UI%20Polish%20and%20Transitions%20Skill%20Library.txt#L118) — Directional Hit Indicator Arc
- [`draw_minimap_radar`](../libraries/UI%20Polish%20and%20Transitions%20Skill%20Library.txt#L230) — Corner Minimap Radar Box

## Visual Polish and Juice Skill Library.txt

- [`create_squash_stretch`](../libraries/Visual%20Polish%20and%20Juice%20Skill%20Library.txt#L60) — Squash and Stretch Spring Scale
- [`create_floating_popups`](../libraries/Visual%20Polish%20and%20Juice%20Skill%20Library.txt#L221) — Floating Damage & Pickup Text Manager
