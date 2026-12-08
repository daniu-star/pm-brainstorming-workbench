export type Role = "ops" | "designer" | "art" | "cto" | "client_dev" | "algo" | "qa" | "user" | "coach" | "interviewer";

export type SessionPhase = "define" | "coach" | "brainstorm" | "interview";

export interface Message {
  role: "user" | "assistant";
  content: string;
  role_name?: string;
  timestamp?: string;
}

export interface Session {
  id: string;
  problem_statement: string;
  phase: SessionPhase;
  messages: Message[];
  canvas_tree: FeatureTree | null;
  created_at: string;
}

export interface FeatureTree {
  root: string;
  branches: Branch[];
}

export interface Branch {
  name: string;
  children: LeafNode[];
}

export interface LeafNode {
  name: string;
  source_role: Role;
  type: "feature" | "risk" | "question" | "insight";
  source_text: string;
}

export interface RoleInfo {
  id: Role;
  name: string;
  color: string;
}

/**
 * 角色识别靠照片 + 名字，不靠色相：全站只有一个主色（青）与一个灯色（琥珀）。
 * 这里保留 color 字段只为兼容旧调用点，取值统一压到同一条低彩度色阶上，
 * 避免「八个角色八种颜色」把一屏撑成调色盘。
 */
const ROLE_INK = "#8b98a5";
export const ROLES: RoleInfo[] = [
  { id: "ops", name: "产品经理", color: ROLE_INK },
  { id: "designer", name: "前端设计师", color: ROLE_INK },
  { id: "art", name: "美术组", color: ROLE_INK },
  { id: "cto", name: "服务端开发", color: ROLE_INK },
  { id: "client_dev", name: "客户端开发", color: ROLE_INK },
  { id: "algo", name: "算法组", color: ROLE_INK },
  { id: "qa", name: "测试组", color: ROLE_INK },
  { id: "user", name: "用户", color: ROLE_INK },
];

export const ROLE_MAP: Record<string, RoleInfo> = {};
ROLES.forEach((r) => (ROLE_MAP[r.id] = r));
// Chinese aliases for all core roles（旧名保留，兼容历史消息）
ROLE_MAP["产品经理"] = { id: "ops", name: "产品经理", color: ROLE_INK };
ROLE_MAP["运营负责人"] = { id: "ops", name: "产品经理", color: ROLE_INK };
ROLE_MAP["前端设计师"] = { id: "designer", name: "前端设计师", color: ROLE_INK };
ROLE_MAP["设计师"] = { id: "designer", name: "前端设计师", color: ROLE_INK };
ROLE_MAP["美术组"] = { id: "art", name: "美术组", color: ROLE_INK };
ROLE_MAP["服务端开发"] = { id: "cto", name: "服务端开发", color: ROLE_INK };
ROLE_MAP["技术负责人"] = { id: "cto", name: "服务端开发", color: ROLE_INK };
ROLE_MAP["客户端开发"] = { id: "client_dev", name: "客户端开发", color: ROLE_INK };
ROLE_MAP["算法组"] = { id: "algo", name: "算法组", color: ROLE_INK };
ROLE_MAP["测试组"] = { id: "qa", name: "测试组", color: ROLE_INK };
ROLE_MAP["用户"] = { id: "user", name: "用户", color: ROLE_INK };
ROLE_MAP["目标用户"] = { id: "user", name: "用户", color: ROLE_INK };
// Coach and interviewer get their own ids (not aliased to "user")
ROLE_MAP["coach"] = { id: "coach", name: "产品教练", color: ROLE_INK };
ROLE_MAP["产品教练"] = { id: "coach", name: "产品教练", color: ROLE_INK };
ROLE_MAP["interviewer"] = { id: "interviewer", name: "AI 面试官", color: ROLE_INK };
ROLE_MAP["AI面试官"] = { id: "interviewer", name: "AI 面试官", color: ROLE_INK };

export interface SessionSummary {
  id: string;
  problem_statement: string;
  phase: string;
  message_count: number;
  created_at: string;
  /** 当前账号在该会话上的角色（第 39 批；旧后端没有该字段时按 owner 处理）。 */
  my_role?: "owner" | "editor" | "viewer";
  /** 会话所有者邮箱（共享会话用来显示「来自谁」）。 */
  owner_email?: string;
}

export const TYPE_CONFIG: Record<string, { label: string; color: string; bg: string }> = {
  feature:  { label: "功能", color: "#7fa98c", bg: "#7fa98c18" },
  risk:     { label: "风险", color: "#c4574a", bg: "#c4574a18" },
  question: { label: "问题", color: "#e08725", bg: "#e0872518" },
  insight:  { label: "洞察", color: "#4e8fa8", bg: "#4e8fa818" },
  // Chinese aliases
  "功能": { label: "功能", color: "#7fa98c", bg: "#7fa98c18" },
  "风险": { label: "风险", color: "#c4574a", bg: "#c4574a18" },
  "问题": { label: "问题", color: "#e08725", bg: "#e0872518" },
  "洞察": { label: "洞察", color: "#4e8fa8", bg: "#4e8fa818" },
};
