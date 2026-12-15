(() => {
  "use strict";
  if (window.PWAPixelPlanHandoff) return;

  const clean = (value, maxLength) => String(value ?? "").replace(/\s+/g, " ").trim().slice(0, maxLength);

  const prepare = (plan, input) => {
    if (!plan || !input || typeof input.value !== "string") return null;
    const workspaceTitle = clean(plan.workspaceTitle, 120);
    const workspaceId = clean(plan.workspaceId, 40);
    const actionLabel = clean(plan.actionLabel, 80);
    const userGoal = clean(plan.userGoal, 1000);
    const objective = clean(plan.objective, 1000);
    if (!workspaceTitle || !workspaceId || !actionLabel || !objective) return null;

    const steps = Array.isArray(plan.suggestedSteps)
      ? plan.suggestedSteps.slice(0, 8).map((step, index) => `${index + 1}. ${clean(step, 500)}`).filter(step => !/^\d+\. $/.test(step))
      : [];
    const lines = [
      "План Pixel для обсуждения с Кати",
      `Рабочий раздел: ${workspaceTitle} (${workspaceId})`,
      `Режим задачи: ${actionLabel}`,
      userGoal ? `Моя исходная задача: ${userGoal}` : "Исходная задача пока не сформулирована.",
      `Цель плана: ${objective}`,
      "Предложенные шаги:",
      ...(steps.length ? steps : ["Шаги не указаны."]),
      "Пожалуйста, проверь план, объясни спорные места и предложи следующий безопасный шаг. Ничего не выполняй без моего отдельного подтверждения."
    ];
    const message = lines.join(" · ");
    input.value = message;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.focus();
    return { message, characterCount: message.length };
  };

  window.PWAPixelPlanHandoff = Object.freeze({ prepare });
})();
