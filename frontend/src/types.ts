// api-spec.md 0-4 공통 객체 (화면에서 쓰는 필드만 적고 나머지는 열어 둔다)
export type Role = 'owner' | 'staff';
export interface User { id: number; username: string; name: string; role: Role }
export interface Page<T> { items: T[]; total: number; page?: number; size?: number; unread_count?: number }
export interface CustomerRef { id: number; name: string }

export interface InquirySummary {
  id: number; channel: string; status: string; inquiry_type: string | null;
  customer: CustomerRef; order_no: string | null; body_preview: string;
  has_attachment: boolean; risk_flags: string[]; risk_matches?: RiskMatch[]; pending_approval_count: number;
  received_at: string; updated_at: string; scenario?: string;
}
export interface Inquiry extends Omit<InquirySummary, 'body_preview'> {
  body: string; attachment_note: string | null; parent_inquiry_id: number | null;
  clarification_count?: number; closed_at: string | null; [k: string]: any;
}
export interface OrderItem { order_item_id?: number; product_name: string; option_name: string; unit_price: number; quantity: number; line_total: number }
export interface Shipment { carrier: string; tracking_no: string; status: string; current_location: string; last_event_at?: string; events: { occurred_at: string; location: string; description: string }[]; [k: string]: any }
export interface Order {
  order_no: string; status: string; customer: CustomerRef; items: OrderItem[];
  items_total?: number; shipping_fee?: number; total_amount: number;
  recipient?: { name: string; phone: string; zip?: string; address1: string; address2: string };
  relabel_required?: boolean; paid_at: string | null; shipped_at: string | null; delivered_at: string | null;
  shipment?: Shipment | null; returns?: Return[]; inquiries?: { id: number; status: string; inquiry_type: string; received_at: string }[];
  [k: string]: any;
}
export interface Return {
  id: number; return_no: string; order_no: string; inquiry_id: number | null; kind: string; reason: string; status: string;
  fee_payer: string | null; return_shipping_fee: number | null; items: OrderItem[]; pickup_date: string | null;
  inspection_result: string | null; refund_amount: number | null; [k: string]: any;
}
export interface RiskMatch { type: 'injection' | 'legal_threat' | string; pattern: string; snippet?: string }
export interface ApprovalSummary {
  id: number; kind: string; status: string; title: string; inquiry_id: number | null; order_no: string | null;
  customer: CustomerRef; warnings: string[]; created_by: string; origin?: string; requested_by?: { id: number; name: string; role: Role } | null;
  created_at: string; waiting_minutes: number;
}
export interface Approval extends ApprovalSummary { [k: string]: any }
export interface Customer { id: number; customer_code?: string; name: string; phone?: string; talktalk_id?: string | null; store_account_id?: string | null; order_count?: number }
export interface Clock { now: string; source: string; is_business_hours: boolean; before_shipping_cutoff: boolean; weekday: string; [k: string]: any }

// 4-2 셀러 비서
export type PageName = 'inquiries' | 'inquiry_detail' | 'approvals' | 'approval_detail' | 'order_detail' | 'returns' | 'products' | 'notifications' | 'shipping_today';
export interface PageContext { page: PageName; order_no?: string | null; inquiry_id?: number | null; approval_id?: number | null; return_no?: string | null; product_id?: number | null }
export interface Budget { assistant_used: number; assistant_limit: number; my_used: number | null; my_limit: number | null; fake_mode: boolean }
export interface AssistantAction { type: 'open_approval' | 'open_order' | 'open_inquiry' | 'open_return' | 'open_product' | 'open_page' | 'ask'; args: Record<string, any>; label: string }
export interface AssistantEvent { seq: number; type: 'turn_started' | 'step' | 'approval_created' | 'answer' | 'actions' | 'error' | 'turn_done'; data: any; created_at: string }
export interface TurnEvents { turn_id: number; status: string; mode: string; done: boolean; next_after: number; events: AssistantEvent[] }
export interface TurnCreated { turn_id: number; conversation_id: number; mode: string; status: string }

export interface ApiError { code: string; message: string; details?: any }

// 모델 비교 채팅 (api-spec 7장 POST /api/dev/compare)
export type CompareResult =
  | { model: string; label: string; ok: true; answer: string; thinking?: string; elapsed_sec: number; tokens: number; chars: number }
  | { model: string; label: string; ok: false; error_code: string; error_message?: string };
