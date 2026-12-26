import { z } from "zod";

export const userSchema = z.object({
  id: z.string(),
  email: z.string(),
  created_at: z.string(),
});
export type User = z.infer<typeof userSchema>;

export const tokenSchema = z.object({
  access_token: z.string(),
  token_type: z.string(),
  expires_in: z.number(),
});

export const documentStatusSchema = z.enum(["pending", "processing", "ready", "failed"]);
export type DocumentStatus = z.infer<typeof documentStatusSchema>;

export const documentSchema = z.object({
  id: z.string(),
  filename: z.string(),
  size_bytes: z.number(),
  status: documentStatusSchema,
  error: z.string().nullable(),
  page_count: z.number().nullable(),
  chunk_count: z.number().nullable(),
  created_at: z.string(),
  updated_at: z.string(),
});
export type DocumentItem = z.infer<typeof documentSchema>;

export const citationSchema = z.object({
  index: z.number(),
  document_id: z.string(),
  filename: z.string(),
  page: z.number(),
  snippet: z.string(),
});
export type Citation = z.infer<typeof citationSchema>;

export const usageSchema = z.object({
  input_tokens: z.number(),
  output_tokens: z.number(),
  total_tokens: z.number(),
});
export type Usage = z.infer<typeof usageSchema>;

export const messageSchema = z.object({
  id: z.string(),
  role: z.enum(["user", "assistant"]),
  content: z.string(),
  citations: z.array(citationSchema),
  usage: usageSchema.nullable(),
  grounded: z.boolean().nullable().default(null),
  followups: z.array(z.string()).default([]),
  created_at: z.string(),
});
export type Message = z.infer<typeof messageSchema>;

export const conversationSchema = z.object({
  id: z.string(),
  title: z.string(),
  document_ids: z.array(z.string()),
  created_at: z.string(),
  updated_at: z.string(),
});
export type Conversation = z.infer<typeof conversationSchema>;

export const conversationDetailSchema = conversationSchema.extend({
  messages: z.array(messageSchema),
});

export const tokenEventSchema = z.object({ text: z.string() });
export const citationsEventSchema = z.object({ citations: z.array(citationSchema) });
export const stepEventSchema = z.object({ name: z.string() });
export const doneEventSchema = z.object({
  message_id: z.string(),
  usage: usageSchema.nullable(),
  grounded: z.boolean().nullable().default(null),
  followups: z.array(z.string()).default([]),
});
export const errorEventSchema = z.object({ code: z.string(), message: z.string() });

export const errorBodySchema = z.object({
  error: z.object({ code: z.string(), message: z.string() }),
});
