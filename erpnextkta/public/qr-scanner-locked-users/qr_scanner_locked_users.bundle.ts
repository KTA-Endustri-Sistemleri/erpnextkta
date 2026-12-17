import { createApp } from "vue";
import App from "./App.vue";

export function mount(selector = "#qr-locked-users-vue-root", _ctx?: any) {
  const app = createApp(App);
  app.config.globalProperties.__ = (window as any).__ || ((s: string) => s);
  app.mount(selector);
  return app;
}

(window as any).qrScannerLockedUsers = { mount };
