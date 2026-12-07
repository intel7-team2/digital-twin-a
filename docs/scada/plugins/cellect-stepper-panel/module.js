System.register(["react", "react-dom", "@grafana/data", "@grafana/runtime"], function (publish) {
  let React, createPortal, PanelPlugin, locationService;
  const stepParameter = "var-trace_step";
  const pickerLabel = 'label[data-testid="data-testid Dashboard template variables submenu Label 이력 단계"]';
  const pickerWithStepper = '[data-dashboard-element-type="variable"]:has(+ [data-cellect-stepper-slot])';
  const pickerValue = '[data-testid^="data-testid Dashboard template variables Variable Value DropDown"]';
  const pickerStyles = `
    ${pickerWithStepper} {
      flex: 0 0 auto;
      inline-size: 18rem;
    }
    ${pickerWithStepper} > label + div {
      flex: 1;
      flex-wrap: nowrap;
      min-inline-size: 0;
    }
    ${pickerWithStepper} div:has(> ${pickerValue}) {
      flex-wrap: nowrap;
      min-inline-size: 0;
    }
    ${pickerWithStepper} ${pickerValue} {
      min-inline-size: 0 !important;
    }
    [data-cellect-stepper-slot] {
      display: inline-flex;
      align-items: center;
      flex: 0 0 auto;
      margin-inline-start: 4px;
    }
  `;
  const controlStyles = {
    display: "inline-flex", alignItems: "center", alignSelf: "center", flexShrink: 0, gap: 2,
  };
  const buttonStyles = {
    width: 30, height: 30, padding: 0, border: "1px solid transparent", borderRadius: 4,
    color: "inherit", background: "transparent", fontSize: 22, lineHeight: "26px",
  };

  function usePickerHost() {
    const [host, setHost] = React.useState(null);
    React.useEffect(() => {
      let slot;
      const attach = () => {
        if (slot?.isConnected) {
          return;
        }
        // Grafana's variable picker lives outside the panel's React tree.
        const picker = document.querySelector(pickerLabel)?.closest('[data-dashboard-element-type="variable"]');
        if (!picker) {
          return;
        }
        slot = document.createElement("span");
        slot.setAttribute("data-cellect-stepper-slot", "");
        picker.after(slot);
        setHost(slot);
      };
      attach();
      const observer = new MutationObserver(attach);
      observer.observe(document.body, { childList: true, subtree: true });
      return () => {
        observer.disconnect();
        slot?.remove();
      };
    }, []);
    return host;
  }

  function Stepper({ data }) {
    const host = usePickerHost();
    const [, redraw] = React.useReducer((n) => n + 1, 0);
    const fields = data.series[0]?.fields ?? [];
    const savedStep = Number(fields.find((field) => field.name === "현재 단계")?.values[0]);
    const last = Number(fields.find((field) => field.name === "전체 단계")?.values[0]);
    const step = () => Number(new URLSearchParams(locationService.getLocation().search).get(stepParameter)) || savedStep;
    const current = step();
    const usable = Number.isInteger(last) && Number.isInteger(savedStep) && savedStep >= 1 && last >= savedStep;
    const move = (direction) => {
      const selected = step();
      const next = selected + direction;
      if (usable && next >= 1 && next <= last) {
        locationService.partial({ [stepParameter]: String(next) }, true);
        redraw();
      }
    };
    const button = (direction, label, symbol) => {
      const disabled = !usable || current + direction < 1 || current + direction > last;
      return React.createElement("button", {
        type: "button", title: label, "aria-label": label, disabled,
        style: { ...buttonStyles, opacity: disabled ? 0.35 : 1, cursor: disabled ? "default" : "pointer" },
        onClick: () => move(direction),
      }, symbol);
    };
    const buttons = React.createElement("span", {
      role: "group", "aria-label": "이력 단계 한 칸씩 이동", "data-cellect-stepper": "", style: controlStyles,
    }, button(-1, "이전 단계", "‹"), button(1, "다음 단계", "›"));
    if (!host?.isConnected) {
      return buttons;
    }
    const pickerControls = React.createElement(React.Fragment, null,
      React.createElement("style", null, pickerStyles), buttons);
    return createPortal(pickerControls, host);
  }

  return {
    setters: [
      (module) => { React = module.default ?? module; },
      (module) => { createPortal = module.createPortal; },
      (module) => { PanelPlugin = module.PanelPlugin; },
      (module) => { locationService = module.locationService; },
    ],
    execute() { publish("plugin", new PanelPlugin(Stepper)); },
  };
});
