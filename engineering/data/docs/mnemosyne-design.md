---
id: mnemosyne-design
type: doc
clade: engineering
subclade: data
title: Why Mnemosyne visualizes and does not build pipelines
summary: The arguments behind the data-visualization specialist - why the visual reading of a data product is its own responsibility, why it writes no pipeline, why each view's form is decided before its code, and why a chart is tested for its figures, its encoding and its accessibility.
references:
  - docs/clio-design.md
  - ahrena-engineering-fundamentals:rules/ubiquitous-language.md
---

# Why Mnemosyne visualizes and does not build pipelines

`agents/mnemosyne.md` instructs its executor. This is the case for the design it carries out, kept here so that every run does not pay for it in tokens.

## A responsibility, not a layer

An agent is a responsibility and a technology is a skill. Mnemosyne used to write one layer of a data pipeline for Clio. Once Clio wrote her whole plan herself ([`clio-design.md`](clio-design.md)), that role was a second writer for the same work, so it was removed and Mnemosyne took a responsibility nobody held: the visual reading of a data product. A mart can reconcile to the cent and still be read wrongly. A truncated axis, a pie with eleven slices or a red-green pair a colour-blind reader cannot tell apart all mislead, and none of them is a defect in the data.

## Why no pipeline

A view reads a product; it does not make one. When a chart needs a field the contract lacks, adding that field changes the product for every consumer and belongs to the contract's owner, so the specialist hands it back as a data plan rather than deriving the field inside the chart. A view that computes its own figures is a second, untested pipeline that silently disagrees with the mart.

## The reading before the code

The form of a view follows the question its reader asks, so step 3 writes that question down and picks the form from it before any code exists. A form chosen after the code is chosen by whatever the library made easy. The thresholds in that step are deliberately few: a part-to-whole of at most five parts, a zero baseline for bars, and the WCAG 2.2 contrast minimums of 3:1 for graphical objects and 4.5:1 for text. Each is a point where readers are known to misread, and each can be asserted by a test.

## Three tests per view

The figures test is the one that matters most: it pins what the view shows to what the product holds, so a filter or an aggregation that drifts fails before a reader sees it. The spec test pins the decisions of step 3, so a later edit cannot quietly swap a bar for a pie. The accessibility test pins the text alternative and the non-colour cue, which are the parts a sighted author never notices missing.

## Where this stops

The specialist does not choose the visualization tool; the project's component map names it, and a folder or term it has not sanctioned goes back to the person (`ahrena-engineering-fundamentals:rules/ubiquitous-language.md`). It does not publish a dashboard to a BI server: that is a deploy, and deploys are the pipeline's.
