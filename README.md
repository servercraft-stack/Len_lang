# Len_lang

## Building starter courses from vocabulary

`vocab_batch1.csv` is a parallel vocabulary source: each row has an English
meaning and its Yorùbá, Igbo, Hausa, French, and Japanese equivalents. Compile
it into learner-ready courses with:

```bash
./environment/bin/python manage.py import_vocab_courses vocab_batch1.csv --replace
```

The command creates one published beginner course per target language. Each CSV
category becomes a focused unit and lesson, while every vocabulary item becomes
a linked lexeme and a type-the-answer recall exercise. It is safe to rerun; use
`--replace` when the source has changed and the generated lesson structure
should be rebuilt.

## Testing a lesson

After importing, start Django and open a lesson test page, for example:

```text
/courses/lessons/1/test/
```

The template presents one question at a time, accepts case- and diacritic-
insensitive answers, shows feedback, and tracks progress through the lesson.
