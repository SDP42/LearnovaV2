import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Lightbulb, RotateCcw, Target, Trophy } from "lucide-react";
import { toast } from "sonner";
import * as api from "@/api";
import AppLayout from "@/components/app/AppLayout";
import QuizCard from "@/components/app/QuizCard";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { PageContainer, PageHeader } from "@/components/app/Page";
import { EmptyState } from "@/components/app/states";
import { QuizIllustration } from "@/components/app/Illustrations";

export default function Quizzes() {
  const [params, setParams] = useSearchParams();
  const jobId = params.get("job") || "";

  const [decks, setDecks] = useState(null);
  const [quizzes, setQuizzes] = useState(null);
  const [error, setError] = useState("");
  const [at, setAt] = useState(0);
  const [score, setScore] = useState(0);
  const [done, setDone] = useState(false);

  useEffect(() => {
    api
      .listMyDecks()
      .then((r) => setDecks(Array.isArray(r) ? r : r?.decks ?? []))
      .catch((e) => setError(e.message));
  }, []);

  useEffect(() => {
    if (!jobId) return;
    setQuizzes(null);
    setAt(0);
    setScore(0);
    setDone(false);
    api
      .getDeck(jobId)
      .then((d) => setQuizzes(d.quizzes ?? []))
      .catch((e) => setError(e.message));
  }, [jobId]);

  const total = quizzes?.length ?? 0;
  const current = quizzes?.[at];

  const pct = useMemo(() => (total ? Math.round((score / total) * 100) : 0), [score, total]);

  return (
    <AppLayout title="Quizzes">
      <PageContainer width="prose" className="mx-0">
        <PageHeader
          title="Checkpoint quizzes"
          subtitle="Run the inline questions generated for one of your decks."
          actions={
            decks && decks.length > 0 ? (
              <Select
                value={jobId}
                onValueChange={(v) => setParams(v ? { job: v } : {})}
              >
                <SelectTrigger className="w-full sm:w-56">
                  <SelectValue placeholder="Choose a deck" />
                </SelectTrigger>
                <SelectContent>
                  {decks.map((d) => (
                    <SelectItem key={d.id ?? d.deck_id} value={String(d.id ?? d.deck_id)}>
                      {d.title ?? d.source_name ?? "Untitled"}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            ) : null
          }
        />

        {error ? (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        ) : null}

        {!jobId ? (
          decks === null ? (
            <div className="lv-skel h-72 rounded-2xl" />
          ) : (
            <EmptyState
              illustration={<QuizIllustration />}
              title={decks.length === 0 ? "No quizzes yet" : "Pick a deck to start"}
              description={
                decks.length === 0
                  ? "Quizzes are written automatically with every deck. Generate one to get checkpoint questions."
                  : "Choose a deck from the menu above to run its checkpoint questions."
              }
              action={decks.length === 0 ? { to: "/app", label: "Create a deck" } : undefined}
            />
          )
        ) : quizzes === null ? (
          <div className="lv-skel h-72 rounded-2xl" />
        ) : total === 0 ? (
          <Card>
            <CardContent className="p-10 text-center text-sm text-muted-foreground">
              This deck has no quiz questions.
            </CardContent>
          </Card>
        ) : done ? (
          <Card className="mx-auto w-full max-w-xl">
            <CardHeader className="items-center gap-2 text-center">
              <span className="grid size-14 place-items-center rounded-2xl bg-[#FCE5D6] text-[#8F3A18]"><Trophy className="size-7" /></span>
              <CardTitle>
                {score} / {total} correct
              </CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col items-center gap-4">
              <p className="text-sm text-muted-foreground">
                {pct >= 80 ? "Excellent recall." : pct >= 50 ? "Solid — review the misses." : "Worth another pass."}
              </p>
              <Button
                variant="outline"
                onClick={() => {
                  setAt(0);
                  setScore(0);
                  setDone(false);
                }}
              >
                <RotateCcw /> Retry
              </Button>
            </CardContent>
          </Card>
        ) : (
          <div className="flex flex-col gap-3">
            <div className="flex items-center gap-3 text-xs text-muted-foreground">
              <span className="tabular-nums">
                {at + 1} / {total}
              </span>
              <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-[#EFE1D4]">
                <div
                  className="h-full rounded-full bg-[#F47B45] transition-all duration-500"
                  style={{ width: `${(at / total) * 100}%` }}
                />
              </div>
              <span className="inline-flex items-center gap-1 tabular-nums">
                <Target className="size-3" /> {score}
              </span>
            </div>
            <QuizCard
              key={at}
              quiz={current}
              position={at + 1}
              total={total}
              onNext={(wasCorrect) => {
                const next = score + (wasCorrect ? 1 : 0);
                if (wasCorrect) setScore(next);
                if (at + 1 >= total) {
                  setDone(true);
                  toast.success(`Quiz complete — ${next} / ${total} correct`);
                } else setAt((i) => i + 1);
              }}
            />
          </div>
        )}

        <Card className="lv-card">
          <CardHeader className="flex flex-row items-center gap-2">
            <Lightbulb className="size-4 text-[#B44A22]" />
            <CardTitle className="text-base">Why checkpoint quizzes</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-2 text-sm leading-relaxed text-muted-foreground">
            <p>
              Retrieving a fact from memory strengthens it far more than re-reading
              it — the <span className="font-medium text-foreground">testing effect</span>.
              Learnova drops a short question every few slides so a lecture becomes
              an active loop instead of a passive scroll.
            </p>
            <p>
              Questions are generated from the slide content just before them, with
              plausible distractors and a one-line explanation revealed after you
              answer. Change how often they appear with{" "}
              <span className="font-medium text-foreground">Quiz every N</span> in{" "}
              <Link to="/app/settings" className="font-semibold text-[#8F3A18] underline">Settings</Link>.
            </p>
            <p className="text-xs">
              Questions are written without any API key; with a key they are
              sharper and use the slide&apos;s own wording more freely.
            </p>
          </CardContent>
        </Card>
      </PageContainer>
    </AppLayout>
  );
}
