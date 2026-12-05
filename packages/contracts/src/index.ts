export type ExtractionMode =
  | "board_exact"
  | "smart_board_notes"
  | "complete_lecture"
  | "original_board_snapshots";

export type BlockType =
  | "heading"
  | "paragraph"
  | "question"
  | "equation"
  | "solution_step"
  | "table"
  | "diagram"
  | "annotation"
  | "code"
  | "correction"
  | "unknown";

export type BoardEventType =
  | "TEXT_ADDED"
  | "TEXT_UPDATED"
  | "TEXT_ERASED"
  | "EQUATION_ADDED"
  | "DIAGRAM_ADDED"
  | "SLIDE_CHANGED"
  | "BOARD_CLEARED"
  | "OCCLUSION_DETECTED"
  | "CORRECTION_DETECTED";

export type JobStatus =
  | "queued"
  | "running"
  | "paused"
  | "completed"
  | "failed"
  | "cancelled";

export type UserRole =
  | "guest"
  | "free_user"
  | "paid_user"
  | "institute_member"
  | "support_agent"
  | "administrator"
  | "super_administrator";

export interface ExtractedBlockDTO {
  id: string;
  block_id: string;
  block_type: BlockType;
  original_text: string;
  latex?: string | null;
  language: string;
  timestamp_start: number;
  timestamp_end: number;
  bounding_box: [number, number, number, number];
  reading_order: number;
  confidence: number;
  source_frame_id?: string | null;
  source_image_reference: string;
  uncertain_regions: Array<{ text?: string; bbox?: number[]; reason?: string }>;
  previous_block_reference?: string | null;
  is_low_confidence: boolean;
  needs_review: boolean;
  verification_status: string;
  verification_notes?: string | null;
  sympy_warning?: string | null;
  diagram_svg?: string | null;
  diagram_crop_url?: string | null;
}

export interface BoardEventDTO {
  id: string;
  event_index: number;
  event_type: BoardEventType;
  timestamp_sec: number;
  frame_id?: string | null;
  bbox?: number[] | null;
  confidence: number;
  recognized_text?: string | null;
  latex?: string | null;
}

export interface ProcessingJobDTO {
  id: string;
  lecture_id: string;
  status: JobStatus;
  current_stage: string;
  progress_percent: number;
  processed_duration_seconds: number;
  extracted_frame_count: number;
  detected_block_count: number;
  detected_equation_count: number;
  completed_chunks: number;
  total_chunks: number;
  estimated_credits: number;
  actual_credits: number;
  estimated_cost_usd: number;
  actual_cost_usd: number;
  error_message?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
}

export interface PlanDTO {
  id: string;
  code: string;
  name: string;
  description: string;
  price_inr: number;
  price_usd: number;
  billing_cycle: string;
  monthly_credits: number;
  max_video_minutes: number;
  features: string[];
  is_active: boolean;
}
