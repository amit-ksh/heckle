import { Icon } from "@heckle/ui";
import type { Channel } from "@/lib/chat";

/** Voice or chatbot, as icon and text (never colour alone). */
export function ChannelLabel({ channel }: { channel: Channel }) {
  const chat = channel === "chat";
  return (
    <span className="channel-label" data-channel={channel}>
      <Icon name={chat ? "chat" : "phone"} size={14} />
      {chat ? "Chatbot" : "Voice"}
    </span>
  );
}
