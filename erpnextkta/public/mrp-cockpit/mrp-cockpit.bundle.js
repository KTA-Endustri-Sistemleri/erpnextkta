import { createApp } from "vue";
import MrpCockpitApp from "./App.vue";

function setup_mrp_cockpit_vue(wrapper) {
  const app = createApp(MrpCockpitApp);
  app.config.globalProperties.__ = window.__ || ((s) => s);
  app.mount(wrapper.get ? wrapper.get(0) : wrapper);
  return app;
}

frappe.ui = frappe.ui || {};
frappe.ui.setup_mrp_cockpit_vue = setup_mrp_cockpit_vue;
export default setup_mrp_cockpit_vue;
