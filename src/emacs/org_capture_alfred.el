;;; org_capture_alfred.el --- Alfred integration for org-capture -*- lexical-binding: t; -*-

;;; Commentary:
;; Helper functions used by the Alfred org-mode-capture workflow.
;;
;; This file is loaded on demand through emacsclient.  It only reads
;; `org-capture-templates' when exporting and does not change the user's
;; configuration.

;;; Code:

(require 'base64)
(require 'cl-lib)
(require 'json)
(require 'org-capture)
(require 'subr-x)

(defconst org-capture-alfred--prompt-regexp
  "%\\^{[^}]*}"
  "Regexp matching a candidate org-capture string prompt.")

(defconst org-capture-alfred--prompt-suffix-chars
  (string-to-list "CgGLptTuU")
  "Characters that turn a %^{...} prompt into a typed prompt.")

(defun org-capture-alfred--string (value)
  "Return VALUE as a display string."
  (cond
   ((stringp value) value)
   ((null value) "")
   ((symbolp value) (symbol-name value))
   (t (format "%s" value))))

(defun org-capture-alfred--escaped-p (template position)
  "Return non-nil if POSITION in TEMPLATE is backslash-escaped."
  (let ((count 0)
        (index (1- position)))
    (while (and (>= index 0) (eq (aref template index) ?\\))
      (setq count (1+ count)
            index (1- index)))
    (cl-oddp count)))

(defun org-capture-alfred--string-prompt-bounds (template)
  "Return (BEG . END) for the first plain %^{...} prompt in TEMPLATE.
Skip escaped prompts and typed prompts such as %^{Tags}g."
  (let ((position 0)
        found)
    (while (and (not found)
                (string-match org-capture-alfred--prompt-regexp template position))
      (let* ((beg (match-beginning 0))
             (end (match-end 0))
             (next (and (< end (length template))
                        (aref template end))))
        (if (or (org-capture-alfred--escaped-p template beg)
                (and next (memq next org-capture-alfred--prompt-suffix-chars)))
            (setq position end)
          (setq found (cons beg end)))))
    found))

(defun org-capture-alfred--join (&rest parts)
  "Join non-empty PARTS with a chevron separator."
  (string-join
   (cl-remove-if (lambda (part) (or (null part) (string-empty-p part))) parts)
   " › "))

(defun org-capture-alfred--expand-file-spec (spec)
  "Expand a safe file SPEC for display and Quick Look.
Function specs are not called during export."
  (cond
   ((null spec) "")
   ((stringp spec)
    (if (string-empty-p spec)
        (or (and org-default-notes-file
                 (org-capture-alfred--expand-file-spec org-default-notes-file))
            "")
      (or (ignore-errors (org-capture-expand-file spec))
          (org-capture-alfred--string spec))))
   ((functionp spec)
    (org-capture-alfred--string spec))
   ((and (symbolp spec) (boundp spec))
    (org-capture-alfred--expand-file-spec (symbol-value spec)))
   (t (org-capture-alfred--string spec))))

(defun org-capture-alfred--target-file (target)
  "Return the expanded file name from a file-based TARGET, or an empty string."
  (if (and (consp target)
           (memq (car target)
                 '(file file+headline file+olp file+olp+datetree
                   file+regexp file+function)))
      (let ((file (nth 1 target)))
        (cond
         ((null file) "")
         ((or (stringp file)
              (and (symbolp file) (boundp file) (not (functionp file))))
          (org-capture-alfred--expand-file-spec file))
         (t "")))
    ""))

(defun org-capture-alfred--target (target)
  "Return a human-readable description of TARGET."
  (if (and (consp target) (symbolp (car target)))
      (let* ((kind (car target))
             (rest (cdr target))
             (file (org-capture-alfred--target-file target))
             (second (org-capture-alfred--string (nth 1 rest)))
             (olp (mapconcat #'org-capture-alfred--string (cdr rest) " › ")))
        (pcase kind
          ('file (org-capture-alfred--join file))
          ('file+headline (org-capture-alfred--join file second))
          ('file+olp (org-capture-alfred--join file olp))
          ('file+olp+datetree
           (if (string-empty-p olp)
               (format "%s (datetree)" file)
             (format "%s › %s (datetree)" file olp)))
          ('file+regexp (org-capture-alfred--join file (concat "/" second "/")))
          ('file+function (org-capture-alfred--join file "function"))
          ('id (org-capture-alfred--join "id" second))
          ('clock "clock")
          ('here "here")
          ('function "function")
          (_ (org-capture-alfred--string target))))
    (org-capture-alfred--string target)))

(defun org-capture-alfred--options (options)
  "Return OPTIONS as an alist suitable for JSON export."
  (let (result)
    (while (and options (cdr options))
      (let ((key (pop options))
            (value (pop options)))
        (when (and (keywordp key) value)
          (push (cons (substring (symbol-name key) 1)
                      (cond
                       ((eq value t) t)
                       ((stringp value) value)
                       ((numberp value) value)
                       ((symbolp value) (symbol-name value))
                       (t (format "%s" value))))
                result))))
    (nreverse result)))

(defun org-capture-alfred--templates ()
  "Return `org-capture-templates' as a JSON-encodable vector."
  (let (result)
    (dolist (entry org-capture-templates)
      (when (and (listp entry)
                 (>= (length entry) 4)
                 (stringp (nth 0 entry))
                 (stringp (nth 1 entry)))
        (let* ((keys (nth 0 entry))
               (description (nth 1 entry))
               (type (nth 2 entry))
               (target (nth 3 entry))
               (template (nth 4 entry))
               (options (nthcdr 5 entry)))
          (push (list (cons "keys" keys)
                      (cons "description" description)
                      (cons "type" (org-capture-alfred--string type))
                      (cons "target" (org-capture-alfred--target target))
                      (cons "file" (org-capture-alfred--target-file target))
                      (cons "template" (org-capture-alfred--string template))
                      (cons "options"
                            (or (org-capture-alfred--options options)
                                (make-hash-table :test #'equal))))
                result))))
    (vconcat (nreverse result))))

(defun org-capture-alfred-export-to-file (&optional path)
  "Write the current capture templates as JSON to PATH.
When PATH is nil, use the ORG_CAPTURE_ALFRED_CACHE environment variable."
  (setq path (or path (getenv "ORG_CAPTURE_ALFRED_CACHE")))
  (unless (and path (not (string-empty-p path)))
    (error "No org-capture cache path provided"))
  (with-temp-file path
    (insert (json-encode (org-capture-alfred--templates))))
  path)

(defun org-capture-alfred--body-placeholder (body)
  "Return a %() placeholder that inserts BODY literally."
  (format "%%(decode-coding-string (base64-decode-string \"%s\") 'utf-8)"
          (base64-encode-string (encode-coding-string body 'utf-8) t)))

(defun org-capture-alfred--append-body (template body)
  "Append BODY to TEMPLATE as a literal %() placeholder."
  (concat template
          (if (string-suffix-p "\n" template) "" "\n")
          (org-capture-alfred--body-placeholder body)))

(defun org-capture-alfred--prepare-template (template)
  "Return TEMPLATE with an %i placeholder for the Alfred text.
The %i placeholder is filled by `org-capture-initial', so the text is
inserted after org-capture's escape processing and is never interpreted
as part of the template."
  (let ((prompt-bounds (org-capture-alfred--string-prompt-bounds template)))
    (cond
     ((string-match-p "%i" template) template)
     (prompt-bounds
      (concat (substring template 0 (car prompt-bounds))
              "%i"
              (substring template (cdr prompt-bounds))))
     ((string-match "%\\?" template)
      (concat (substring template 0 (match-beginning 0))
              "%i%?"
              (substring template (match-end 0))))
     (t (concat template "%i")))))

(defun org-capture-alfred-run (keys &optional text body)
  "Open an org-capture buffer for KEYS, prefilled with TEXT and BODY."
  (unless (and (stringp keys) (not (string-empty-p keys)))
    (error "No org-capture template key provided"))
  (let* ((entry (org-capture-select-template keys))
         (text (string-trim (or text "")))
         (body (string-trim (or body "")))
         (origin (current-buffer)))
    (unless (and (listp entry) (>= (length entry) 4))
      (error "No org-capture template found for key %S" keys))
    (let* ((entry (copy-sequence entry))
           (template (nth 4 entry)))
      (when (and (stringp template) (not (string-empty-p text)))
        (setf (nth 4 entry)
              (org-capture-alfred--prepare-template template)))
      (when (and (stringp template) (not (string-empty-p body)))
        (setf (nth 4 entry)
              (org-capture-alfred--append-body (nth 4 entry) body)))
      ;; `emacsclient --eval' waits for the evaluated expression, so defer the
      ;; interactive call.  This keeps Alfred from timing out when a template
      ;; prompts in the Emacs minibuffer.
      (run-at-time
       0 nil
       (lambda ()
         (when (display-graphic-p)
           (select-frame-set-input-focus (selected-frame)))
         (let ((org-capture-entry entry)
               ;; Bind an empty string too, so org-capture never picks up an
               ;; unrelated active region from the server's current buffer.
               (org-capture-initial text))
           (if (and (buffer-live-p origin) (not (minibufferp origin)))
               (with-current-buffer origin
                 (org-capture))
             (org-capture)))
         (when (display-graphic-p)
           (select-frame-set-input-focus (selected-frame)))
         (message "org-capture-alfred: opened template %s" keys)))
      keys)))

(provide 'org-capture-alfred)
;;; org_capture_alfred.el ends here
