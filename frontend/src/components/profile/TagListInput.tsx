import { useState, type KeyboardEvent } from "react";
import { Plus, X } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

interface TagListInputProps {
  id: string;
  label: string;
  placeholder: string;
  values: string[];
  onChange: (next: string[]) => void;
  maxItems?: number;
  maxItemLength?: number;
  disabled?: boolean;
}

export function TagListInput({
  id,
  label,
  placeholder,
  values,
  onChange,
  maxItems = 30,
  maxItemLength = 60,
  disabled = false,
}: TagListInputProps) {
  const [draft, setDraft] = useState("");
  const [localError, setLocalError] = useState<string | null>(null);

  const addTag = () => {
    const cleaned = draft.trim().replace(/\s+/g, " ");
    if (!cleaned) {
      return;
    }
    if (cleaned.length > maxItemLength) {
      setLocalError(`Each entry must be at most ${maxItemLength} characters.`);
      return;
    }
    if (values.length >= maxItems) {
      setLocalError(`You can add at most ${maxItems} items.`);
      return;
    }
    if (values.some((item) => item.toLowerCase() === cleaned.toLowerCase())) {
      setDraft("");
      setLocalError(null);
      return;
    }
    setLocalError(null);
    setDraft("");
    onChange([...values, cleaned]);
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Enter") {
      event.preventDefault();
      addTag();
    }
  };

  return (
    <div className="space-y-2">
      <div className="flex gap-2">
        <Input
          id={id}
          aria-label={label}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={placeholder}
          disabled={disabled || values.length >= maxItems}
        />
        <Button
          type="button"
          variant="secondary"
          onClick={addTag}
          disabled={disabled || !draft.trim() || values.length >= maxItems}
        >
          <Plus className="h-4 w-4" />
          Add
        </Button>
      </div>
      {localError && (
        <p role="alert" className="text-xs text-danger">
          {localError}
        </p>
      )}
      {values.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {values.map((tag) => (
            <Badge key={tag} variant="neutral" className="gap-1.5 py-1 pl-2.5 pr-1.5">
              <span>{tag}</span>
              <button
                type="button"
                disabled={disabled}
                onClick={() => onChange(values.filter((item) => item !== tag))}
                aria-label={`Remove ${tag}`}
                className="rounded-full p-0.5 hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <X className="h-3 w-3" />
              </button>
            </Badge>
          ))}
        </div>
      )}
    </div>
  );
}
