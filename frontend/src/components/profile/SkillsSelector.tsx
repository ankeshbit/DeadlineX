import { useEffect, useState } from "react";
import { Search, X } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { useAuth } from "@/providers/AuthProvider";
import type { SkillOut } from "@/types/api";

interface SkillsSelectorProps {
  selectedSkills: SkillOut[];
  onChange: (nextSkills: SkillOut[]) => void;
  maxSkills?: number;
  disabled?: boolean;
}

export function SkillsSelector({
  selectedSkills,
  onChange,
  maxSkills = 30,
  disabled = false,
}: SkillsSelectorProps) {
  const { api } = useAuth();
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SkillOut[]>([]);
  const [loading, setLoading] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      setLoading(true);
      setSearchError(null);
      api
        .searchSkills(query.trim(), 12, 0)
        .then((res) => {
          if (!controller.signal.aborted) {
            setResults(res.items);
          }
        })
        .catch(() => {
          if (!controller.signal.aborted) {
            setSearchError("Unable to search skills right now.");
          }
        })
        .finally(() => {
          if (!controller.signal.aborted) {
            setLoading(false);
          }
        });
    }, 150);

    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [api, query]);

  const selectedIds = new Set(selectedSkills.map((s) => s.id));
  const atLimit = selectedSkills.length >= maxSkills;

  const handleAdd = (skill: SkillOut) => {
    if (disabled || atLimit || selectedIds.has(skill.id)) {
      return;
    }
    onChange([...selectedSkills, skill]);
  };

  const handleRemove = (skillId: string) => {
    if (disabled) {
      return;
    }
    onChange(selectedSkills.filter((skill) => skill.id !== skillId));
  };

  const availableSuggestions = results.filter((skill) => !selectedIds.has(skill.id));

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between text-xs text-muted-foreground">
        <span>Search catalog skills</span>
        <span>
          {selectedSkills.length} / {maxSkills} selected
        </span>
      </div>

      <div className="relative">
        <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-muted-foreground" />
        <Input
          aria-label="Search skills"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search skills (e.g. Python, React, SQL)..."
          className="pl-9"
          disabled={disabled}
        />
      </div>

      {selectedSkills.length > 0 && (
        <div className="flex flex-wrap gap-2" aria-label="Selected skills">
          {selectedSkills.map((skill) => (
            <Badge key={skill.id} variant="default" className="gap-1.5 py-1 pl-2.5 pr-1.5">
              <span>{skill.name}</span>
              <button
                type="button"
                disabled={disabled}
                onClick={() => handleRemove(skill.id)}
                aria-label={`Remove ${skill.name}`}
                className="rounded-full p-0.5 hover:bg-primary/20 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <X className="h-3 w-3" />
              </button>
            </Badge>
          ))}
        </div>
      )}

      {searchError ? (
        <p role="alert" className="text-xs text-danger">
          {searchError}
        </p>
      ) : loading ? (
        <p className="text-xs text-muted-foreground">Searching skills...</p>
      ) : availableSuggestions.length > 0 ? (
        <div className="flex flex-wrap gap-1.5" aria-label="Skill suggestions">
          {availableSuggestions.map((skill) => (
            <button
              key={skill.id}
              type="button"
              disabled={disabled || atLimit}
              onClick={() => handleAdd(skill)}
              className="rounded-full border border-border bg-background px-2.5 py-1 text-xs font-medium text-foreground transition-colors hover:border-primary hover:text-primary disabled:cursor-not-allowed disabled:opacity-50"
            >
              + {skill.name}
            </button>
          ))}
        </div>
      ) : (
        <p className="text-xs text-muted-foreground">
          {query.trim() ? "No matching skills found." : "All matching skills are selected."}
        </p>
      )}
    </div>
  );
}
