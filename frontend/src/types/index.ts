export interface Constraint {
  text: string
  kind?: 'soft' | 'hard'
}

export interface TravelRequest {
  city: string
  days: number
  budget_cny?: number | null
  interests: string[]
  constraints: Constraint[]
  dates?: string | null
  origin_city?: string | null
  group?: string | null
  travelers?: number
  hotel_level?: '经济型' | '舒适型' | '豪华型'
  hotel_name?: string | null
}

export interface Spot {
  poi_id: string
  name: string
  day: number
  start: string
  end: string
  ticket_cny: number
  duration_min: number
  address?: string
  lat?: number | null
  lon?: number | null
  category?: string
  rating?: number | null
  tags?: string[]
  photo?: string
  photos?: string[]
}

export interface DayPlan {
  day: number
  spots: Spot[]
}

export interface TrainSchedule {
  trip: string
  name?: string
  train_type?: string
  is_hsr?: boolean
  departure_station?: string
  departure_time?: string
  arrival_station?: string
  arrival_time?: string
  duration_min?: number
  distance_km?: number | null
  one_way_cny?: number | null
  spaces?: Array<{ seat: string; price_cny: number }>
}

export interface LocalTransitLeg {
  day: number
  from_name: string
  to_name: string
  mode: string
  lines: string[]
  duration_min: number
  walking_m?: number
  distance_km?: number | null
  fare_cny: number
  taxi_fee_cny?: number | null
  summary: string
  source?: string
  source_label?: string
}

export interface BudgetBreakdown {
  tickets: number
  tickets_per_person?: number
  spot_tickets?: Record<string, number>
  ticket_source?: string
  ticket_source_label?: string
  ticket_note?: string
  hotel: number
  hotel_level: string
  hotel_nights: number
  hotel_rooms: number
  hotel_price_per_night?: number
  hotel_name?: string | null
  hotel_rating?: number | null
  hotel_address?: string
  hotel_tel?: string
  hotel_photo?: string
  hotel_distance_km?: number | null
  hotel_source?: string
  hotel_source_label?: string
  hotel_options?: Array<{
    id?: string
    name?: string
    level?: string
    rating?: number | null
    address?: string
    tel?: string
    photo?: string
    distance_km?: number | null
    price_per_night?: number
    total?: number
    source?: string
  }>
  hotel_note?: string
  meals: number
  local_transport: number
  local_transport_source?: string
  local_transport_source_label?: string
  local_transit_legs?: LocalTransitLeg[]
  intercity_transport: number
  intercity_one_way_cny?: number | null
  intercity_mode: string
  intercity_origin?: string | null
  intercity_distance_km?: number | null
  intercity_recommended_train?: TrainSchedule | null
  intercity_trains?: TrainSchedule[]
  intercity_note?: string
  intercity_source?: string
  intercity_source_label?: string
  intercity_reference?: Record<string, unknown>
  travelers: number
  total: number
  budget_cny?: number | null
  within_budget: boolean
  assumptions?: Record<string, string>
}

export interface Itinerary {
  city: string
  days: DayPlan[]
  total_cost_cny: number
  budget_breakdown?: BudgetBreakdown | null
}

export interface Violation {
  type: string
  severity: 'low' | 'high'
  detail: string
  evidence: string
}

export interface CheckResult {
  check: string
  ok: boolean
  error_type?: string
  detail?: string
}

export interface AgentTraceStep {
  step: number
  node: string
  tool: string
  ok: boolean
  error_type?: string
  detail?: Record<string, unknown>
  latency_ms?: number
  tokens?: { prompt?: number; completion?: number }
}

export interface TripDiffSpot {
  poi_id: string
  name: string
  start?: string
  end?: string
}

export interface TripDiffTimeChange {
  poi_id: string
  name: string
  before_start: string
  before_end: string
  after_start: string
  after_end: string
}

export interface TripDiffDay {
  day: number
  added: TripDiffSpot[]
  removed: TripDiffSpot[]
  time_changed: TripDiffTimeChange[]
}

export interface TripDiff {
  changed: boolean
  added_count: number
  removed_count: number
  time_changed_count: number
  cost_before_cny: number
  cost_after_cny: number
  cost_delta_cny: number
  days: TripDiffDay[]
  summary: string
}

export interface TripRevisionItem {
  id: number
  version: number
  parent_trip_id?: number | null
  engine?: string
  status: string
  revision_note: string
  diff_summary: string
  cost_cny: number
  created_at: string
}

export interface GenerateResponse {
  request: TravelRequest
  itinerary: Itinerary | null
  violations: Violation[]
  status: 'success' | 'partial' | 'honest_fail' | 'error'
  engine?: string
  token_usage: { prompt_tokens: number; completion_tokens: number; total_tokens: number }
  cost_cny: number
  duration_ms: number
  trip_id: number
  session_id?: string
  parent_trip_id?: number | null
  revision_note?: string
  diff?: TripDiff | null
  agent_trace?: AgentTraceStep[]
}

export interface TripDetail {
  id: number
  request: TravelRequest
  itinerary: Itinerary
  violations: Violation[]
  checks: CheckResult[]
  token_usage: { prompt_tokens: number; completion_tokens: number; total_tokens: number }
  status: string
  engine?: string
  cost_cny: number
  duration_ms: number
  created_at: string
  session_id?: string
  parent_trip_id?: number | null
  revision_note?: string
  diff?: TripDiff | null
  revisions?: TripRevisionItem[]
  agent_trace?: AgentTraceStep[]
}

export interface TripSummary {
  id: number
  city: string
  days: number
  status: string
  cost_cny: number
  created_at: string
}

export interface GuideHit {
  id?: string
  text: string
  metadata?: {
    city?: string
    source?: string
    chunk_id?: number
    platform?: string
    source_url?: string
    title?: string
    note?: string
  }
  score?: number
  sources?: string[]
}
