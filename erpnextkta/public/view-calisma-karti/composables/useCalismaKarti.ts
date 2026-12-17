import { ref, onUnmounted, watch } from "vue";
import { devDebug } from "../utils/devLog";

const __ = (...args: any[]) => (window as any).__(...args);

const DEFAULT_DETAIL_INTERVAL_SEC = 3;
const SELF_ECHO_WINDOW_MS = 2000;
const DOC_ROOM_DOCTYPE = "Calisma Karti";
const EVENT_DOC_CHANGED = "kta_calisma_karti:doc_changed";

function getFrappe(): any {
    if (typeof window !== "undefined" && (window as any).frappe) {
        return (window as any).frappe;
    }
    return typeof frappe !== "undefined" ? frappe : undefined;
}

function resolveDetailIntervalSec(): number {
    const raw = Number(
        getFrappe()?.boot?.kta_calisma_karti_refresh?.detay_yenileme_araligi_sn
    );
    return Number.isFinite(raw) && raw > 0 ? raw : DEFAULT_DETAIL_INTERVAL_SEC;
}

export function useCalismaKarti(docname: { readonly value: string | null }) {
    const loading = ref(false);
    const silentRefreshing = ref(false);
    const doc = ref<any | null>(null);
    const lastRefreshTime = ref(0);
    const pendingUpdate = ref(false);
    const showAutoPausedModal = ref(false);
    const autoPausedCards = ref<any[]>([]);

    const detayIntervalSec = resolveDetailIntervalSec();

    let loadSeq = 0;
    let isUnmounted = false;
    let queuedSilentRefresh = false;
    let lastLocalMutationAt: number | null = null;

    let connectHandler: (() => void) | null = null;
    let docHandler: ((payload: any) => void) | null = null;
    let docTimer: ReturnType<typeof setTimeout> | null = null;
    let boundDocname: string | null = null;

    function clearDocTimer(): void {
        if (docTimer !== null) {
            clearTimeout(docTimer);
            docTimer = null;
        }
    }

    async function load(opts: { silent?: boolean } = {}): Promise<void> {
        const requestedDocname = docname.value;
        if (!requestedDocname || isUnmounted) return;

        const silent = Boolean(opts?.silent);
        const seq = ++loadSeq;

        if (silent) {
            silentRefreshing.value = true;
        } else {
            loading.value = true;
            silentRefreshing.value = false;
        }

        try {
            const r = await getFrappe().call(
                "erpnextkta.kta_calisma_karti.api.get_calisma_karti_detail",
                { name: requestedDocname }
            );
            if (isUnmounted || seq !== loadSeq || docname.value !== requestedDocname) {
                return;
            }
            doc.value = r?.message || null;
            clearDocTimer();
        } catch (e) {
            if (isUnmounted || seq !== loadSeq || docname.value !== requestedDocname) {
                return;
            }
            if (silent) {
                console.error("Silent detail refresh failed", e);
                return;
            }
            throw e;
        } finally {
            if (seq === loadSeq) {
                loading.value = false;
                silentRefreshing.value = false;
                if (!isUnmounted && docname.value === requestedDocname) {
                    lastRefreshTime.value = Date.now();
                    pendingUpdate.value = false;
                    if (queuedSilentRefresh) {
                        queuedSilentRefresh = false;
                        void load({ silent: true });
                    }
                }
            }
        }
    }

    // --------------------
    // Realtime (Socket.IO) - native doc room live detail refresh
    // --------------------
    function isSelfEcho(payload: any): boolean {
        const currentUser = getFrappe()?.session?.user;
        if (!payload?.triggered_by || !currentUser) return false;
        if (payload.triggered_by !== currentUser) return false;
        if (lastLocalMutationAt === null) return false;
        return (Date.now() - lastLocalMutationAt) < SELF_ECHO_WINDOW_MS;
    }

    function bindDocRealtime(name: string) {
        const rt = getFrappe()?.realtime;
        if (!rt || !name || isUnmounted) return;
        if (boundDocname === name) return;
        if (boundDocname) {
            unbindDocRealtime(boundDocname);
        }

        boundDocname = name;

        const subscribeDocRoom = () => {
            if (isUnmounted || boundDocname !== name) return;
            getFrappe()?.realtime?.doc_subscribe?.(DOC_ROOM_DOCTYPE, name);
            devDebug("[useCalismaKarti] Subscribed doc room", name);
        };

        connectHandler = subscribeDocRoom;
        docHandler = (payload: any) => {
            if (isUnmounted || boundDocname !== name) return;
            if (payload?.name && payload.name !== boundDocname) return;

            if (isSelfEcho(payload)) {
                devDebug("[useCalismaKarti] Suppressed self-echo", payload);
                return;
            }

            if (loading.value || silentRefreshing.value) {
                queuedSilentRefresh = true;
                pendingUpdate.value = true;
                return;
            }

            const now = Date.now();
            const intervalMs = detayIntervalSec * 1000;
            const timeSinceLast = now - lastRefreshTime.value;

            if (timeSinceLast >= intervalMs) {
                clearDocTimer();
                pendingUpdate.value = false;
                void load({ silent: true });
            } else {
                pendingUpdate.value = true;
                clearDocTimer();
                const delay = Math.max(0, intervalMs - timeSinceLast);
                docTimer = setTimeout(() => {
                    docTimer = null;
                    if (isUnmounted || boundDocname !== name) return;
                    if (loading.value || silentRefreshing.value) {
                        queuedSilentRefresh = true;
                        pendingUpdate.value = true;
                        return;
                    }
                    void load({ silent: true });
                }, delay);
            }
        };

        subscribeDocRoom();
        rt.on?.("connect", connectHandler);
        rt.on?.(EVENT_DOC_CHANGED, docHandler);
    }

    function unbindDocRealtime(name: string) {
        if (!name || boundDocname !== name) return;
        const rt = getFrappe()?.realtime;
        if (rt) {
            rt.doc_unsubscribe?.(DOC_ROOM_DOCTYPE, name);
            if (connectHandler) rt.off?.("connect", connectHandler);
            if (docHandler) rt.off?.(EVENT_DOC_CHANGED, docHandler);
        }
        devDebug("[useCalismaKarti] Unsubscribed doc room", name);

        connectHandler = null;
        docHandler = null;
        clearDocTimer();
        pendingUpdate.value = false;
        queuedSilentRefresh = false;
        boundDocname = null;
    }

    function refreshNow(): void {
        clearDocTimer();
        pendingUpdate.value = false;
        if (!docname.value || isUnmounted) {
            queuedSilentRefresh = false;
            return;
        }
        if (loading.value || silentRefreshing.value) {
            queuedSilentRefresh = true;
            return;
        }
        queuedSilentRefresh = false;
        void load({ silent: true });
    }

    async function refreshAfter<T>(fn: () => Promise<T>): Promise<T> {
        lastLocalMutationAt = Date.now();
        const res = await fn();
        lastLocalMutationAt = Date.now();
        await load({ silent: true });
        return res;
    }

    async function checkActiveCardData(): Promise<{
        has_incomplete: boolean;
        mode?: "hard" | "soft";
        card_name?: string;
        card_label?: string;
        missing?: string[];
    }> {
        const r = await getFrappe().call(
            "erpnextkta.kta_calisma_karti.api.check_active_card_data"
        );
        return r.message || { has_incomplete: false };
    }

    async function callIslem(
        islem_tipi: string,
        durus_nedeni: string | null = null,
        aciklama: string | null = null,
        tamamlanan_miktar: number | null = null
    ) {
        return refreshAfter(() =>
            getFrappe().call({
                method:
                    "erpnextkta.kta_calisma_karti.doctype.calisma_karti.calisma_karti.islem_yap",
                args: {
                    docname: docname.value,
                    islem_tipi,
                    durus_nedeni,
                    aciklama,
                    tamamlanan_miktar,
                },
                freeze: true,
                freeze_message: __("İşlem yapılıyor..."),
            })
        );
    }

    async function updateQC(kalite_kontrol: string) {
        return refreshAfter(() =>
            getFrappe().call("erpnextkta.kta_calisma_karti.api.update_kalite_kontrol", {
                name: docname.value,
                kalite_kontrol: (kalite_kontrol || "").trim(),
            })
        );
    }

    async function addHurda(payload: {
        parca_no: string;
        hurda_nedeni: string;
        miktar: number;
        aciklama?: string | null;
    }) {
        return refreshAfter(() =>
            getFrappe().call("erpnextkta.kta_calisma_karti.api_impl.hurda.add_hurda", {
                name: docname.value,
                ...payload,
            })
        );
    }

    async function updateHurda(payload: {
        rowname: string;
        parca_no: string;
        hurda_nedeni: string;
        miktar: number;
        aciklama?: string | null;
    }) {
        return refreshAfter(() =>
            getFrappe().call("erpnextkta.kta_calisma_karti.api_impl.hurda.update_hurda", {
                name: docname.value,
                ...payload,
            })
        );
    }

    async function deleteHurda(rowname: string) {
        return refreshAfter(() =>
            getFrappe().call("erpnextkta.kta_calisma_karti.api_impl.hurda.delete_hurda", {
                name: docname.value,
                rowname,
            })
        );
    }

    async function addAltOperasyon(payload: {
        alt_operasyon: string;
        hammadde?: string;
        adet: number;
        uom?: string;
        note?: string;
    }) {
        return refreshAfter(() =>
            getFrappe().call("erpnextkta.kta_calisma_karti.api.add_alt_operasyon_kaydi", {
                calisma_karti: docname.value,
                ...payload,
            })
        );
    }

    async function updateAltOperasyon(payload: {
        row_id: string;
        alt_operasyon: string;
        hammadde?: string;
        adet: number;
        uom?: string;
        note?: string;
    }) {
        return refreshAfter(() =>
            getFrappe().call("erpnextkta.kta_calisma_karti.api.update_alt_operasyon_kaydi", {
                calisma_karti: docname.value,
                ...payload,
            })
        );
    }

    async function deleteAltOperasyon(row_id: string) {
        return refreshAfter(() =>
            getFrappe().call("erpnextkta.kta_calisma_karti.api.delete_alt_operasyon_kaydi", {
                calisma_karti: docname.value,
                row_id,
            })
        );
    }

    async function addIdcOlcumu(payload: any) {
        return refreshAfter(() =>
            getFrappe().call("erpnextkta.kta_calisma_karti.api.add_idc_olcumu", {
                name: docname.value,
                ...payload,
            })
        );
    }

    async function updateIdcOlcumu(payload: any) {
        return refreshAfter(() =>
            getFrappe().call("erpnextkta.kta_calisma_karti.api.update_idc_olcumu", {
                name: docname.value,
                ...payload,
            })
        );
    }

    async function deleteIdcOlcumu(rowname: string) {
        return refreshAfter(() =>
            getFrappe().call("erpnextkta.kta_calisma_karti.api.delete_idc_olcumu", {
                name: docname.value,
                rowname,
            })
        );
    }

    async function addKrimpOlcumu(payload: any) {
        return refreshAfter(() =>
            getFrappe().call("erpnextkta.kta_calisma_karti.api.add_krimp_olcumu", {
                name: docname.value,
                payload,
            })
        );
    }

    async function updateKrimpOlcumu(payload: any) {
        return refreshAfter(() =>
            getFrappe().call("erpnextkta.kta_calisma_karti.api.update_krimp_olcumu", {
                name: docname.value,
                ...payload,
            })
        );
    }

    async function deleteKrimpOlcumu(rowname: string) {
        return refreshAfter(() =>
            getFrappe().call("erpnextkta.kta_calisma_karti.api.delete_krimp_olcumu", {
                name: docname.value,
                rowname,
            })
        );
    }

    async function addEnjeksiyonOlcumu(payload: any) {
        return refreshAfter(() =>
            getFrappe().call("erpnextkta.kta_calisma_karti.api.add_enjeksiyon_olcumu", {
                name: docname.value,
                payload,
            })
        );
    }

    async function updateEnjeksiyonOlcumu(payload: any) {
        return refreshAfter(() =>
            getFrappe().call("erpnextkta.kta_calisma_karti.api.update_enjeksiyon_olcumu", {
                name: docname.value,
                ...payload,
            })
        );
    }

    async function deleteEnjeksiyonOlcumu(rowname: string) {
        return refreshAfter(() =>
            getFrappe().call("erpnextkta.kta_calisma_karti.api.delete_enjeksiyon_olcumu", {
                name: docname.value,
                rowname,
            })
        );
    }

    async function addBarkodKaydi(payload: any) {
        return refreshAfter(() =>
            getFrappe().call("erpnextkta.kta_calisma_karti.api.add_barkod_kaydi", {
                name: docname.value,
                ...payload,
            })
        );
    }

    async function updateBarkodKaydi(payload: any) {
        return refreshAfter(() =>
            getFrappe().call("erpnextkta.kta_calisma_karti.api.update_barkod_kaydi", {
                name: docname.value,
                ...payload,
            })
        );
    }

    async function deleteBarkodKaydi(rowname: string) {
        return refreshAfter(() =>
            getFrappe().call("erpnextkta.kta_calisma_karti.api.delete_barkod_kaydi", {
                name: docname.value,
                rowname,
            })
        );
    }

    async function getQcTemplates() {
        return getFrappe().call({
            method: "erpnextkta.kta_calisma_karti.api.get_qc_templates_for_ck",
            args: { ck_name: docname.value },
        });
    }

    async function getTemplateDetails(template_name: string) {
        return getFrappe().call({
            method: "erpnextkta.kta_calisma_karti.api.get_template_details",
            args: { template_name },
        });
    }

    async function submitStandardQC(payload: { template_name: string; readings: any[]; sample_size?: number; intent?: string; rowname?: string }) {
        return refreshAfter(() =>
            getFrappe().call({
                method: "erpnextkta.kta_calisma_karti.api.submit_kta_quality_inspection",
                args: {
                    ck_name: docname.value,
                    ...payload,
                },
                freeze: true,
                freeze_message: __("Kalite belgesi oluşturuluyor..."),
            })
        );
    }

    async function checkAutoPausedCards() {
        const operatorName = doc.value?.operator;
        if (!operatorName) return;

        return getFrappe().call({
            method: 'erpnextkta.kta_calisma_karti.doctype.calisma_karti.calisma_karti.get_auto_paused_cards',
            args: { operator: operatorName },
            callback: function(r: any) {
                const cards = r.message || [];
                const other_cards = cards.filter((c: any) => c.name !== docname.value);
                
                if (other_cards.length > 0) {
                    autoPausedCards.value = other_cards;
                    showAutoPausedModal.value = true;
                }
            }
        });
    }

    async function handleAutoPausedAction(action: 'baslat' | 'git', targetDocname: string) {
        if (action === 'git') {
            return;
        }

        return new Promise<void>((resolve, reject) => {
            getFrappe().call({
                method: 'erpnextkta.kta_calisma_karti.doctype.calisma_karti.calisma_karti.islem_yap',
                args: { docname: targetDocname, islem_tipi: 'Baslat' },
                freeze: false,
                callback: function(r: any) {
                    if (r.message && r.message.status === 'success') {
                        resolve();
                    } else {
                        reject(new Error(__("İşlem başarısız.")));
                    }
                }
            });
        });
    }

    // When docname changes (route changes), re-bind realtime listener
    watch(
        () => docname.value,
        (next, prev) => {
            if (prev !== undefined && prev !== next) {
                loadSeq++;
                loading.value = false;
                silentRefreshing.value = false;
            }
            if (prev) unbindDocRealtime(prev);
            if (next) bindDocRealtime(next);
        },
        { immediate: true }
    );

    onUnmounted(() => {
        isUnmounted = true;
        if (boundDocname) unbindDocRealtime(boundDocname);
        clearDocTimer();
    });

    return {
        loading,
        silentRefreshing,
        doc,
        load,
        refreshNow,
        checkActiveCardData,
        callIslem,
        updateQC,
        addHurda,
        updateHurda,
        deleteHurda,
        addIdcOlcumu,
        updateIdcOlcumu,
        deleteIdcOlcumu,
        addKrimpOlcumu,
        updateKrimpOlcumu,
        deleteKrimpOlcumu,
        addEnjeksiyonOlcumu,
        updateEnjeksiyonOlcumu,
        deleteEnjeksiyonOlcumu,
        addBarkodKaydi,
        updateBarkodKaydi,
        deleteBarkodKaydi,
        addAltOperasyon,
        updateAltOperasyon,
        deleteAltOperasyon,
        getQcTemplates,
        getTemplateDetails,
        submitStandardQC,
        pendingUpdate,
        showAutoPausedModal,
        autoPausedCards,
        checkAutoPausedCards,
        handleAutoPausedAction
    };
}
