export interface Order {
  order_no: string
  order_type: string
  business_id: string | null
  status: string
  amount_cents: number
  payment_method: string | null
  created_at: string
  paid_at: string | null
}

export interface RoomBoardItem {
  id: string
  number: string
  status: string
  maintenance: boolean
  room_use_id: string | null
  booking_id: string | null
  actual_end_at: string | null
}

export interface TicketVerificationRecord {
  id: string
  verified_at: string
  order_no: string
  contact_phone: string | null
  category: string
  locker_number: string | null
}

export interface PrivateVerificationRecord {
  id: string
  verified_at: string | null
  order_no: string
  contact_phone: string | null
  room_number: string
  actual_start_at: string
  actual_end_at: string
  status: string
}

export interface FoodOrder extends Order {
  id: string
  food_order_id: string
  pickup_no: string
  utensils: number | null
  dining_scene: "PRIVATE_ROOM" | "PUBLIC_RESTAURANT"
  fulfillment_target: string | null
  location_label: string | null
  fulfillment_status: string
  exception_reason: string | null
  room_number: string | null
  delivered_at: string | null
  items: Array<{ name_snapshot: string; quantity: number; unit_price_cents: number }>
}

export interface AccessOverview {
  cards: Array<{ id: string; physical_uid: string; status: string }>
  lockers: Array<{ id: string; number: string; zone: string; status: string; manual_use_id: string | null; ticket_no: string | null }>
  deposits: Array<{ id: string; ticket_id: string; amount_cents: number; status: string; refund_id: string | null }>
  bindings: Array<{ id: string; card_id: string; locker_id: string; deposit_id: string; room_use_id: string | null; status: string }>
  device_tasks: Array<{ locker_id?: string | null; id: string; task_no: string; task_type: string; status: string; raw_error: string }>
}

export interface Exceptions {
  refunds: Array<{ refund_no: string; status: string; amount_cents: number }>
  paid_exceptions: Array<{ order_no: string; order_type: string; amount_cents: number; status: string }>
  device_unknown: Array<{ id: string; task_no: string; raw_error: string }>
  room_conflicts: Array<{ id: string; order_id: string; status: string }>
  food_delivery: Array<{ id: string; reason: string }>
}
