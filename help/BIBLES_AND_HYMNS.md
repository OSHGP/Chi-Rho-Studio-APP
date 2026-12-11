# Bibles and Hymns

[Contents](README.md)

## Prepare Scripture

1. Open **Settings > Content Libraries > Bibles**. In **Automatic**, use
   **Refresh Catalog**, choose a translation and use **Download and Install**.
   In **Manual**, use **Import Bible** for a supported file you have permission
   to use.
2. In the main **Bible** tab, choose **Primary translation** and enter a
   reference in **Passage**, such as `John 3:16` or `Hebrews 7:26-8:8`.
3. Choose **Add Next** to queue it. For a bilingual reading, choose
   **Parallel translation** and review the second translation and layout.
   Use **Update Selected** to change one queued passage or
   **Apply to All in Queue** to apply the chosen configuration across
   Bible items. Review any exceptions reported after the operation.
   **Biblical Source Texts** uses configured Hebrew or Greek source editions
   where available.

## Sermon reference lists

Choose **File > Import Bible References…** to append a TXT or CSV reference
list. Each plain text line can contain one reference:

    Psalm 23*
    John 3:16
    Romans 8:28-30

An asterisk before or after a reference marks the Opening Passage in headed
and headerless lists. A headed CSV can also use the **Opening Passage**
column. The first marked passage wins. If a list has no translation column,
CRS uses **Default Bible translation** from **Settings > General >
Application**.

**File > Export Bible References…** produces six columns:

    Reference,Translation 1,Translation 2,Layout,Notes,Opening Passage

Keep quoted multiline notes in their cells. Use the
[TXT list](../examples/sermon_references.txt),
[minimal CSV](../examples/sermon_references_minimal.csv) or
[full CSV](../examples/sermon_references.csv) as a starting point.

## Prepare hymns

In **Settings > Content Libraries > Hymns**, choose **Import Files…** for
CRS hymn text, OpenLyrics XML or a CRS Hymnal ZIP. If an import fails,
**View Example** in the report opens guidance for the affected format inside
CRS. **Open Example Folder** opens the example location. Read the
[individual hymn template](../examples/hymn_template.md) or
[Hymnal ZIP example](../examples/hymnal_zip_example.md) offline.

In the main **Hymns** tab, find the hymn and add it to the queue with
**Add Next**. Review the verse and chorus order during rehearsal.

See [About](../ABOUT.md#content-and-permissions) for content permissions
and [Service Queue](SERVICE_QUEUE.md) for live use.

[Online Wiki](https://github.com/OSHGP/Chi-Rho-Studio-APP/wiki) for
translation formats, CSV examples and longer Hymnal workflows.
