import {officerRequest, noticeBlob} from "./api";

function postAgent(url, data = {}) {
  return officerRequest(url, {body: data, timeout: 60000});
}

export function runAgentTriage(payload = {}) {
  return postAgent("/agent/triage", payload);
}

export function triageProject(projectId, reviewDate) {
  return postAgent(
    "/agent/triage-project/" + encodeURIComponent(projectId) + (reviewDate ? "?review_date=" + encodeURIComponent(reviewDate) : ""),
    {}
  );
}

export function runCrossDocAudit(payload = {}) {
  return postAgent("/agent/audit", payload);
}

export function stageEscalationNotice(payload, reviewDate) {
  return officerRequest("/agent/actions/stage-escalation",{body:payload,params:{review_date:reviewDate}});
}

export function stageVerificationTask(payload, reviewDate) {
  return officerRequest("/agent/actions/stage-task",{body:payload,params:{review_date:reviewDate}});
}

export function stageReviewBrief(payload) {
  return postAgent("/agent/actions/stage-brief", payload);
}

export function approveAgentAction(actionId, payload = { approver_label: "Monitoring Officer" }) {
  return postAgent(`/agent/actions/${actionId}/approve`, payload);
}

export function dismissAgentAction(actionId, payload = { reviewer_label: "Monitoring Officer" }) {
  return postAgent(`/agent/actions/${actionId}/dismiss`, payload);
}

export function updateFollowUpTask(taskId, status) {
  return postAgent(`/agent/tasks/${taskId}/status`, { status });
}

export async function openNoticePdf(actionId) {
  const blob = await noticeBlob(actionId);
  const url = URL.createObjectURL(blob);
  window.open(url, "_blank", "noopener,noreferrer");
  window.setTimeout(() => URL.revokeObjectURL(url), 60000);
}
