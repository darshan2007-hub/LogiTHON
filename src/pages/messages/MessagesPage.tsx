import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Check,
  CheckCheck,
  MessageSquare,
  Search,
  Send,
  Wifi,
  WifiOff,
} from 'lucide-react';
import { PageHeader } from '../../components/common/PageHeader';
import { useApp } from '../../context/AppContext';
import {
  createMessagingSocket,
  DirectMessageContact,
  DirectMessageRecord,
  fetchConversationMessagesApi,
  fetchMessageContactsApi,
  markConversationReadApi,
  sendDirectMessageApi,
} from '../../services/messagingApi';

const ROLE_DISPLAY: Record<string, string> = {
  exporter: 'Exporter',
  freight_forwarder: 'Freight Forwarder',
  customs_broker: 'Customs Broker',
  transporter: 'Transporter',
  shipping_line: 'Shipping Line',
  warehouse: 'Warehouse',
  airline: 'Airline',
  ground_handler: 'Ground Handler',
  destination_agent: 'Destination Agent',
  admin: 'Admin',
};

function formatTime(iso: string | null | undefined): string {
  if (!iso) return '';
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return '';
  return dt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

export const MessagesPage: React.FC = () => {
  const { user, addToast, ecosystemOverview } = useApp();
  const [contacts, setContacts] = useState<DirectMessageContact[]>([]);
  const [search, setSearch] = useState('');
  const [selectedContactId, setSelectedContactId] = useState<string>('');
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<DirectMessageRecord[]>([]);
  const [draftBody, setDraftBody] = useState('');
  const [shipmentTag, setShipmentTag] = useState('');
  const [loadingContacts, setLoadingContacts] = useState(true);
  const [loadingThread, setLoadingThread] = useState(false);
  const [sending, setSending] = useState(false);
  const [socketConnected, setSocketConnected] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const threadEndRef = useRef<HTMLDivElement | null>(null);
  const selectedContact = useMemo(
    () => contacts.find((c) => c.user_id === selectedContactId) ?? null,
    [contacts, selectedContactId]
  );

  const availableShipments = useMemo(
    () => ecosystemOverview?.shipments ?? [],
    [ecosystemOverview]
  );

  const loadContacts = useCallback(
    async (query = '') => {
      try {
        const list = await fetchMessageContactsApi(user.id, user.role, query);
        setContacts(list);
        if (!selectedContactId && list.length > 0) {
          setSelectedContactId(list[0].user_id);
          setActiveConversationId(list[0].conversation_id);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Unable to load contacts.');
      } finally {
        setLoadingContacts(false);
      }
    },
    [user.id, user.role, selectedContactId]
  );

  useEffect(() => {
    void loadContacts(search);
  }, [loadContacts, search]);

  const loadThread = useCallback(
    async (convId: string | null) => {
      if (!convId) {
        setMessages([]);
        return;
      }
      setLoadingThread(true);
      try {
        const detail = await fetchConversationMessagesApi(user.id, user.role, convId);
        setMessages(detail.messages);
        if (detail.messages.some((m) => m.recipient_user_id === user.id && !m.is_read)) {
          await markConversationReadApi(user.id, user.role, convId);
          setContacts((prev) =>
            prev.map((c) =>
              c.conversation_id === convId ? { ...c, unread_count: 0 } : c
            )
          );
          setMessages((prev) =>
            prev.map((m) =>
              m.recipient_user_id === user.id ? { ...m, is_read: true } : m
            )
          );
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Unable to load conversation.');
      } finally {
        setLoadingThread(false);
      }
    },
    [user.id, user.role]
  );

  useEffect(() => {
    void loadThread(activeConversationId);
  }, [activeConversationId, loadThread]);

  useEffect(() => {
    threadEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages.length]);

  // Real-time Socket.IO subscription
  useEffect(() => {
    const socket = createMessagingSocket();
    if (!socket) return;

    socket.on('connect', () => setSocketConnected(true));
    socket.on('disconnect', () => setSocketConnected(false));

    socket.on('new_message', (msg: DirectMessageRecord) => {
      const involvesSelected =
        selectedContactId &&
        (msg.sender_user_id === selectedContactId ||
          msg.recipient_user_id === selectedContactId);

      if (involvesSelected || msg.conversation_id === activeConversationId) {
        setActiveConversationId(msg.conversation_id);
        setMessages((prev) =>
          prev.some((m) => m.message_id === msg.message_id) ? prev : [...prev, msg]
        );
        if (msg.recipient_user_id === user.id) {
          socket.emit('mark_read', { conversation_id: msg.conversation_id });
        }
      }

      setContacts((prev) => {
        const peerId =
          msg.sender_user_id === user.id ? msg.recipient_user_id : msg.sender_user_id;
        return prev.map((c) => {
          if (c.user_id !== peerId) return c;
          const shouldIncrement =
            msg.recipient_user_id === user.id &&
            msg.sender_user_id !== selectedContactId;
          return {
            ...c,
            conversation_id: msg.conversation_id,
            last_message_preview: msg.body.slice(0, 120),
            last_message_at: msg.created_at,
            unread_count: shouldIncrement ? c.unread_count + 1 : 0,
          };
        });
      });
    });

    socket.on(
      'messages_read',
      (payload: { conversation_id: string; message_ids: string[]; read_at: string }) => {
        if (payload.conversation_id === activeConversationId) {
          const idSet = new Set(payload.message_ids);
          setMessages((prev) =>
            prev.map((m) =>
              idSet.has(m.message_id)
                ? { ...m, is_read: true, read_at: payload.read_at }
                : m
            )
          );
        }
      }
    );

    return () => {
      socket.disconnect();
    };
  }, [user.id, selectedContactId, activeConversationId]);

  const handleSelectContact = (contact: DirectMessageContact) => {
    setSelectedContactId(contact.user_id);
    setActiveConversationId(contact.conversation_id);
    setError(null);
  };

  const handleSend = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!selectedContact || !draftBody.trim() || sending) return;
    setSending(true);
    setError(null);
    try {
      const sent = await sendDirectMessageApi(user.id, user.role, {
        recipient_user_id: selectedContact.user_id,
        body: draftBody.trim(),
        shipment_id: shipmentTag || null,
      });
      setActiveConversationId(sent.conversation_id);
      setMessages((prev) =>
        prev.some((m) => m.message_id === sent.message_id) ? prev : [...prev, sent]
      );
      setContacts((prev) =>
        prev.map((c) =>
          c.user_id === selectedContact.user_id
            ? {
                ...c,
                conversation_id: sent.conversation_id,
                last_message_preview: sent.body.slice(0, 120),
                last_message_at: sent.created_at,
              }
            : c
        )
      );
      setDraftBody('');
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unable to send message.';
      setError(msg);
      addToast({ title: 'Message failed', description: msg, variant: 'error' });
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Real-Time Partner Messaging"
        title="Messages"
        description="Direct, private, PostgreSQL-persisted conversations with authorized logistics stakeholders."
        actions={
          <span
            className={`inline-flex items-center gap-1.5 rounded-sm border px-3 py-1.5 text-xs font-medium ${
              socketConnected
                ? 'border-[#BFE0CB] bg-[#EBF5EF] text-[#28734D]'
                : 'border-[#DDD8D0] bg-white text-[#77736D]'
            }`}
          >
            {socketConnected ? (
              <>
                <Wifi className="h-3.5 w-3.5" /> Live Socket.IO Connected
              </>
            ) : (
              <>
                <WifiOff className="h-3.5 w-3.5" /> Connecting...
              </>
            )}
          </span>
        }
      />

      {error && (
        <div className="rounded-sm border border-[#EBBAB0] bg-[#FDF0ED] px-4 py-2.5 text-xs text-[#B42318]">
          {error}
        </div>
      )}

      <div className="grid min-h-[560px] grid-cols-1 overflow-hidden rounded-sm border border-[#DDD8D0] bg-white lg:grid-cols-12">
        {/* Left: Authorized Registered Contacts */}
        <aside className="flex flex-col border-b border-[#DDD8D0] lg:col-span-4 lg:border-b-0 lg:border-r">
          <div className="border-b border-[#EEEAE2] p-3">
            <div className="relative">
              <Search className="absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#77736D]" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search registered partners..."
                className="w-full rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] py-2 pl-8 pr-3 text-xs focus:border-[#1A1A1A] focus:bg-white focus:outline-none"
              />
            </div>
          </div>

          <div className="flex-1 divide-y divide-[#EEEAE2] overflow-y-auto">
            {loadingContacts ? (
              <p className="p-4 text-xs text-[#77736D]">Loading registered stakeholders...</p>
            ) : contacts.length === 0 ? (
              <div className="p-6 text-center text-xs text-[#77736D]">
                <MessageSquare className="mx-auto h-6 w-6 text-[#9C978F]" />
                <p className="mt-2 font-medium text-[#1A1A1A]">No authorized registered partners found</p>
                <p className="mt-1">Registered partner accounts matching your role permissions will appear here.</p>
              </div>
            ) : (
              contacts.map((c) => {
                const active = c.user_id === selectedContactId;
                return (
                  <button
                    key={c.user_id}
                    type="button"
                    onClick={() => handleSelectContact(c)}
                    className={`flex w-full items-start justify-between gap-2 px-4 py-3 text-left transition-colors ${
                      active ? 'bg-[#F9EAE3]' : 'hover:bg-[#FAF8F5]'
                    }`}
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <p className="truncate text-xs font-semibold text-[#1A1A1A]">{c.name}</p>
                        <span className="shrink-0 rounded-sm border border-[#DDD8D0] bg-white px-1.5 py-0.5 text-[10px] font-medium text-[#5C5852]">
                          {ROLE_DISPLAY[c.role] || c.role}
                        </span>
                      </div>
                      <p className="truncate text-[11px] text-[#77736D]">{c.company}</p>
                      {c.last_message_preview && (
                        <p className="mt-1 truncate text-[11px] text-[#4F4B45]">
                          {c.last_message_preview}
                        </p>
                      )}
                    </div>
                    <div className="flex flex-col items-end gap-1">
                      {c.last_message_at && (
                        <span className="text-[10px] text-[#77736D]">
                          {formatTime(c.last_message_at)}
                        </span>
                      )}
                      {c.unread_count > 0 && (
                        <span className="rounded-full bg-[#D94E28] px-1.5 py-0.5 text-[10px] font-semibold text-white">
                          {c.unread_count}
                        </span>
                      )}
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </aside>

        {/* Right: Active Conversation Thread */}
        <section className="flex flex-col lg:col-span-8">
          {!selectedContact ? (
            <div className="flex flex-1 flex-col items-center justify-center p-8 text-center text-xs text-[#77736D]">
              <MessageSquare className="h-8 w-8 text-[#9C978F]" />
              <p className="mt-2 font-serif text-base font-medium text-[#1A1A1A]">
                Select a stakeholder to start messaging
              </p>
              <p className="mt-1">
                Messages are delivered instantly via Socket.IO and persisted in PostgreSQL.
              </p>
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#DDD8D0] bg-[#FAF8F5] px-5 py-3">
                <div>
                  <p className="text-sm font-semibold text-[#1A1A1A]">
                    {selectedContact.name}{' '}
                    <span className="ml-1 text-xs font-normal text-[#77736D]">
                      ({selectedContact.company})
                    </span>
                  </p>
                  <p className="text-[11px] text-[#77736D]">
                    {ROLE_DISPLAY[selectedContact.role] || selectedContact.role}
                    {selectedContact.location ? ` · ${selectedContact.location}` : ''}
                  </p>
                </div>
                {availableShipments.length > 0 && (
                  <select
                    aria-label="Optional shipment tag"
                    value={shipmentTag}
                    onChange={(e) => setShipmentTag(e.target.value)}
                    className="rounded-sm border border-[#DDD8D0] bg-white px-2.5 py-1.5 text-[11px] text-[#1A1A1A]"
                  >
                    <option value="">General Conversation</option>
                    {availableShipments.map((s) => (
                      <option key={s.shipment_id} value={s.shipment_id}>
                        Ref: {s.shipment_id}
                      </option>
                    ))}
                  </select>
                )}
              </div>

              <div className="flex-1 space-y-3 overflow-y-auto p-5 max-h-[420px]">
                {loadingThread ? (
                  <p className="text-xs text-[#77736D]">Loading messages...</p>
                ) : messages.length === 0 ? (
                  <p className="text-center text-xs text-[#77736D] py-10">
                    No messages yet with {selectedContact.name}. Send the first message below.
                  </p>
                ) : (
                  messages.map((m) => {
                    const isMine = m.sender_user_id === user.id;
                    return (
                      <div
                        key={m.message_id}
                        className={`flex flex-col ${isMine ? 'items-end' : 'items-start'}`}
                      >
                        <div
                          className={`max-w-[78%] rounded-sm border px-3.5 py-2.5 text-xs ${
                            isMine
                              ? 'border-[#1A1A1A] bg-[#1A1A1A] text-white'
                              : 'border-[#DDD8D0] bg-[#FAF8F5] text-[#1A1A1A]'
                          }`}
                        >
                          {m.shipment_id && (
                            <p
                              className={`mb-1 text-[10px] font-semibold uppercase tracking-wider ${
                                isMine ? 'text-[#F3B09A]' : 'text-[#D94E28]'
                              }`}
                            >
                              Shipment: {m.shipment_id}
                            </p>
                          )}
                          <p className="whitespace-pre-wrap leading-relaxed">{m.body}</p>
                        </div>
                        <div className="mt-1 flex items-center gap-1.5 text-[10px] text-[#77736D]">
                          <span>{formatTime(m.created_at)}</span>
                          {isMine &&
                            (m.is_read ? (
                              <span className="inline-flex items-center gap-0.5 font-medium text-[#28734D]">
                                <CheckCheck className="h-3 w-3" /> Read{' '}
                                {m.read_at ? formatTime(m.read_at) : ''}
                              </span>
                            ) : (
                              <span className="inline-flex items-center gap-0.5">
                                <Check className="h-3 w-3" /> Sent
                              </span>
                            ))}
                        </div>
                      </div>
                    );
                  })
                )}
                <div ref={threadEndRef} />
              </div>

              <form
                onSubmit={handleSend}
                className="flex items-end gap-2 border-t border-[#DDD8D0] bg-[#FAF8F5] p-3"
              >
                <textarea
                  rows={2}
                  value={draftBody}
                  onChange={(e) => setDraftBody(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.shiftKey) {
                      e.preventDefault();
                      void handleSend();
                    }
                  }}
                  placeholder={`Message ${selectedContact.name}... (Enter to send, Shift+Enter for newline)`}
                  className="flex-1 rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-xs focus:border-[#1A1A1A] focus:outline-none"
                />
                <button
                  type="submit"
                  disabled={sending || !draftBody.trim()}
                  className="inline-flex items-center gap-1.5 rounded-sm bg-[#D94E28] px-4 py-2.5 text-xs font-medium text-white hover:bg-[#BC3E22] disabled:opacity-50"
                >
                  <Send className="h-3.5 w-3.5" />
                  {sending ? 'Sending...' : 'Send'}
                </button>
              </form>
            </>
          )}
        </section>
      </div>
    </div>
  );
};
