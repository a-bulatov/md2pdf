# md2pdf example

This document exercises the main features of the converter: headings,
paragraphs, emphasis, code, lists, quotes, tables, links and — of course —
Mermaid diagrams and Cyrillic text.

## Emphasis and inline styles

Текст на русском языке рендерится без проблем, потому что шрифты встроены
в программу. You can use **bold**, *italic*, ***bold italic***, `inline code`,
~~strikethrough~~ and [links](https://example.com).

## Lists

1. First ordered item
2. Second item
   - Nested bullet
   - Another nested bullet
3. Third item

- Unordered item
- Another one

## Blockquote

> Knowledge is of two kinds: we know a subject ourselves, or we know where
> we can find information upon it.

## Table

| Name      | Language | Year |
|-----------|----------|------|
| Python    | Guido    | 1991 |
| Rust      | Mozilla  | 2010 |
| Go        | Google   | 2009 |

## Code block

```python
def greet(name: str) -> str:
    return f"Hello, {name}!"
```

## Mermaid: flowchart

```mermaid
flowchart LR
    A[Start] --> B{Decision}
    B -- yes --> C[Do work]
    B -- no --> D[Stop]
    C --> E((Done))
```

## Mermaid: sequence

```mermaid
sequenceDiagram
    participant Client
    participant Server
    Client->>Server: GET /api
    activate Server
    Server-->>Client: 200 OK
    deactivate Server
```

## Mermaid: pie

```mermaid
pie title Browser share
    "Chrome" : 65
    "Safari" : 18
    "Firefox" : 8
    "Other" : 9
```

## Mermaid: class

```mermaid
classDiagram
    class Animal {
        +String name
        +speak() void
    }
    class Dog {
        +fetch() void
    }
    Animal <|-- Dog
```

## Mermaid: state

```mermaid
stateDiagram-v2
    [*] --> Idle
    Idle --> Running : start
    Running --> Idle : stop
    Running --> [*] : finish
```
