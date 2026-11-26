"use client";

import { useCallback, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ChatWorkspace } from "@/components/ChatWorkspace";
import { CitationInspector } from "@/components/CitationInspector";
import { SettingsDialog } from "@/components/SettingsDialog";
import { VaultSidebar } from "@/components/VaultSidebar";
import {
  type CitationItem,
  myragApi,
  type SettingsUpdatePayload,
  streamChat,
} from "@/lib/api";

export default function HomePage() {
  const queryClient = useQueryClient();
  const [manualSessionId, setManualSessionId] = useState<string | null>(null);
  const [selectedCollections, setSelectedCollections] = useState<string[]>([]);
  const [selectedCitation, setSelectedCitation] = useState<CitationItem | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);

  const [isStreaming, setIsStreaming] = useState(false);
  const [streamingText, setStreamingText] = useState("");
  const [streamingStatus, setStreamingStatus] = useState("");

  const { data: tree } = useQuery({
    queryKey: ["vault-tree"],
    queryFn: myragApi.getVaultTree,
  });

  const { data: sessions = [] } = useQuery({
    queryKey: ["chat-sessions"],
    queryFn: myragApi.listSessions,
  });

  const activeSessionId = manualSessionId ?? sessions[0]?.id ?? null;

  const { data: settings } = useQuery({
    queryKey: ["app-settings"],
    queryFn: myragApi.getSettings,
  });

  const { data: messages = [] } = useQuery({
    queryKey: ["chat-messages", activeSessionId],
    queryFn: () => myragApi.listMessages(activeSessionId!),
    enabled: Boolean(activeSessionId),
  });

  const { data: chunkDetail } = useQuery({
    queryKey: ["chunk-detail", selectedCitation?.chunk_id],
    queryFn: () => myragApi.getChunkDetail(selectedCitation!.chunk_id),
    enabled: Boolean(selectedCitation?.chunk_id),
  });

  const syncMutation = useMutation({
    mutationFn: myragApi.syncVault,
    onSuccess: (report) => {
      queryClient.invalidateQueries({ queryKey: ["vault-tree"] });
      toast.success(
        `Đồng bộ xong (+${report.added} mới, ~${report.updated} cập nhật, -${report.deleted} xóa)`
      );
      if (report.errors.length > 0) {
        toast.warning(`Có ${report.errors.length} lỗi nhỏ khi đọc tài liệu.`);
      }
    },
    onError: (err: Error) => {
      toast.error(`Lỗi đồng bộ kho: ${err.message}`);
    },
  });

  const createSessionMutation = useMutation({
    mutationFn: () => myragApi.createSession(selectedCollections),
    onSuccess: (session) => {
      queryClient.invalidateQueries({ queryKey: ["chat-sessions"] });
      setManualSessionId(session.id);
      setSelectedCitation(null);
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const deleteSessionMutation = useMutation({
    mutationFn: myragApi.deleteSession,
    onSuccess: (_, deletedId) => {
      queryClient.invalidateQueries({ queryKey: ["chat-sessions"] });
      if (activeSessionId === deletedId) {
        setManualSessionId(null);
        setSelectedCitation(null);
      }
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const handleToggleCollection = useCallback((name: string) => {
    setSelectedCollections((prev) =>
      prev.includes(name) ? prev.filter((item) => item !== name) : [...prev, name]
    );
  }, []);

  const handleSendMessage = useCallback(
    async (query: string) => {
      if (isStreaming) return;
      let sid = activeSessionId;
      if (!sid) {
        const created = await myragApi.createSession(selectedCollections);
        sid = created.id;
        setManualSessionId(sid);
        await queryClient.invalidateQueries({ queryKey: ["chat-sessions"] });
      }

      setIsStreaming(true);
      setStreamingText("");
      setStreamingStatus("Đang khởi tạo truy vấn…");

      try {
        await streamChat(
          {
            session_id: sid,
            query,
            collections: selectedCollections.length > 0 ? selectedCollections : null,
          },
          {
            onStatus: (msg) => setStreamingStatus(msg),
            onToken: (piece) => setStreamingText((prev) => prev + piece),
            onCitations: (cits) => {
              if (cits.length > 0) {
                setSelectedCitation(cits[0]);
              }
            },
            onError: (detail) => {
              toast.error(detail);
            },
          }
        );
      } catch (err) {
        toast.error(err instanceof Error ? err.message : "Lỗi kết nối stream");
      } finally {
        setIsStreaming(false);
        setStreamingStatus("");
        setStreamingText("");
        await queryClient.invalidateQueries({ queryKey: ["chat-messages", sid] });
        await queryClient.invalidateQueries({ queryKey: ["chat-sessions"] });
      }
    },
    [activeSessionId, isStreaming, queryClient, selectedCollections]
  );

  const handleSaveSettings = async (payload: SettingsUpdatePayload) => {
    await myragApi.updateSettings(payload);
    await queryClient.invalidateQueries({ queryKey: ["app-settings"] });
    toast.success("Đã lưu cài đặt MyRAG");
  };

  const activeSession = sessions.find((s) => s.id === activeSessionId);

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-background text-foreground">
      <div className={mobileSidebarOpen ? "fixed inset-y-0 left-0 z-40 flex md:static" : "hidden md:flex"}>
        <VaultSidebar
          tree={tree}
          selectedCollections={selectedCollections}
          onToggleCollection={handleToggleCollection}
          onSelectAllCollections={() => setSelectedCollections([])}
          onSyncVault={() => syncMutation.mutate()}
          isSyncing={syncMutation.isPending}
          sessions={sessions}
          activeSessionId={activeSessionId}
          onSelectSession={(id) => {
            setManualSessionId(id);
            setMobileSidebarOpen(false);
          }}
          onNewSession={() => {
            createSessionMutation.mutate();
            setMobileSidebarOpen(false);
          }}
          onDeleteSession={(id) => deleteSessionMutation.mutate(id)}
          onOpenSettings={() => setSettingsOpen(true)}
        />
      </div>

      {mobileSidebarOpen && (
        <div
          className="fixed inset-0 z-30 bg-black/40 md:hidden"
          onClick={() => setMobileSidebarOpen(false)}
        />
      )}

      <ChatWorkspace
        session={activeSession}
        messages={messages}
        selectedCollections={selectedCollections}
        streamingText={streamingText}
        streamingStatus={streamingStatus}
        isStreaming={isStreaming}
        onSendMessage={handleSendMessage}
        onSelectCitation={(cit) => setSelectedCitation(cit)}
        selectedChunkId={selectedCitation?.chunk_id ?? null}
        onToggleSidebar={() => setMobileSidebarOpen((v) => !v)}
      />

      <CitationInspector
        citation={selectedCitation}
        fullContent={chunkDetail?.content}
        onClose={() => setSelectedCitation(null)}
      />

      <SettingsDialog
        open={settingsOpen}
        onOpenChange={setSettingsOpen}
        settings={settings}
        onSave={handleSaveSettings}
      />
    </div>
  );
}
