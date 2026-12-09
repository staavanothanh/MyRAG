import * as React from "react";
import { cn } from "@/lib/utils";

export interface Icons8Props extends React.HTMLAttributes<HTMLSpanElement> {
  size?: number | string;
}

function createIcons8Icon(fileName: string, displayName: string) {
  const IconComponent = React.forwardRef<HTMLSpanElement, Icons8Props>(
    ({ className, size, style, ...props }, ref) => {
      const url = `/icons/icons8/${fileName}.png`;
      const sizeStyle: React.CSSProperties | undefined =
        size !== undefined
          ? {
              width: typeof size === "number" ? `${size}px` : size,
              height: typeof size === "number" ? `${size}px` : size,
            }
          : undefined;

      return (
        <span
          ref={ref}
          aria-hidden="true"
          className={cn(
            "inline-block h-4 w-4 shrink-0 align-middle bg-current select-none",
            className
          )}
          style={{
            maskImage: `url("${url}")`,
            WebkitMaskImage: `url("${url}")`,
            maskSize: "contain",
            WebkitMaskSize: "contain",
            maskRepeat: "no-repeat",
            WebkitMaskRepeat: "no-repeat",
            maskPosition: "center",
            WebkitMaskPosition: "center",
            ...sizeStyle,
            ...style,
          }}
          {...props}
        />
      );
    }
  );
  IconComponent.displayName = displayName;
  return IconComponent;
}

export const AlertTriangle = createIcons8Icon("AlertTriangle", "AlertTriangle");
export const ArrowDown = createIcons8Icon("ArrowDown", "ArrowDown");
export const BookOpen = createIcons8Icon("BookOpen", "BookOpen");
export const Bookmark = createIcons8Icon("Bookmark", "Bookmark");
export const Brain = createIcons8Icon("Brain", "Brain");
export const Check = createIcons8Icon("Check", "Check");
export const CheckCircle2 = createIcons8Icon("CheckCircle2", "CheckCircle2");
export const CheckIcon = createIcons8Icon("Check", "CheckIcon");
export const ChevronDown = createIcons8Icon("ChevronDown", "ChevronDown");
export const ChevronLeft = createIcons8Icon("ChevronLeft", "ChevronLeft");
export const ChevronRight = createIcons8Icon("ChevronRight", "ChevronRight");
export const Clock = createIcons8Icon("Clock", "Clock");
export const CloudDownload = createIcons8Icon("CloudDownload", "CloudDownload");
export const Columns2 = createIcons8Icon("Columns2", "Columns2");
export const Copy = createIcons8Icon("Copy", "Copy");
export const CornerDownLeft = createIcons8Icon("CornerDownLeft", "CornerDownLeft");
export const Download = createIcons8Icon("Download", "Download");
export const ExternalLink = createIcons8Icon("ExternalLink", "ExternalLink");
export const FileSearch = createIcons8Icon("FileSearch", "FileSearch");
export const FileText = createIcons8Icon("FileText", "FileText");
export const Filter = createIcons8Icon("Filter", "Filter");
export const FolderOpen = createIcons8Icon("FolderOpen", "FolderOpen");
export const Globe = createIcons8Icon("Globe", "Globe");
export const Info = createIcons8Icon("Info", "Info");
export const List = createIcons8Icon("List", "List");
export const ListFilter = createIcons8Icon("ListFilter", "ListFilter");
export const ListTree = createIcons8Icon("ListTree", "ListTree");
export const Loader2 = createIcons8Icon("Loader2", "Loader2");
export const Lock = createIcons8Icon("Lock", "Lock");
export const Maximize2 = createIcons8Icon("Maximize2", "Maximize2");
export const Menu = createIcons8Icon("Menu", "Menu");
export const MessageSquare = createIcons8Icon("MessageSquare", "MessageSquare");
export const MessageSquarePlus = createIcons8Icon("MessageSquarePlus", "MessageSquarePlus");
export const Minimize2 = createIcons8Icon("Minimize2", "Minimize2");
export const MinusIcon = createIcons8Icon("MinusIcon", "MinusIcon");
export const Moon = createIcons8Icon("Moon", "Moon");
export const PanelLeftClose = createIcons8Icon("PanelLeftClose", "PanelLeftClose");
export const PanelLeftOpen = createIcons8Icon("PanelLeftOpen", "PanelLeftOpen");
export const Paperclip = createIcons8Icon("Paperclip", "Paperclip");
export const Pencil = createIcons8Icon("Pencil", "Pencil");
export const Plus = createIcons8Icon("Plus", "Plus");
export const RefreshCw = createIcons8Icon("RefreshCw", "RefreshCw");
export const RotateCw = createIcons8Icon("RotateCw", "RotateCw");
export const Scale = createIcons8Icon("Scale", "Scale");
export const Search = createIcons8Icon("Search", "Search");
export const Send = createIcons8Icon("Send", "Send");
export const Settings = createIcons8Icon("Settings", "Settings");
export const ShieldAlert = createIcons8Icon("ShieldAlert", "ShieldAlert");
export const ShieldCheck = createIcons8Icon("ShieldCheck", "ShieldCheck");
export const SlidersHorizontal = createIcons8Icon("SlidersHorizontal", "SlidersHorizontal");
export const Sparkles = createIcons8Icon("Sparkles", "Sparkles");
export const Square = createIcons8Icon("Square", "Square");
export const Sun = createIcons8Icon("Sun", "Sun");
export const Table2 = createIcons8Icon("Table2", "Table2");
export const Trash2 = createIcons8Icon("Trash2", "Trash2");
export const Type = createIcons8Icon("Type", "Type");
export const Undo2 = createIcons8Icon("Undo2", "Undo2");
export const Upload = createIcons8Icon("Upload", "Upload");
export const Wrench = createIcons8Icon("Wrench", "Wrench");
export const X = createIcons8Icon("X", "X");
export const XCircle = createIcons8Icon("XCircle", "XCircle");
export const ZoomIn = createIcons8Icon("ZoomIn", "ZoomIn");
export const ZoomOut = createIcons8Icon("ZoomOut", "ZoomOut");
