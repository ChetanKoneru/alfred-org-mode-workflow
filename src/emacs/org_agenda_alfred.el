;;; org_agenda_alfred.el --- Alfred agenda integration -*- lexical-binding: t; -*-

;;; Commentary:
;; Export available views and open agendas in a dedicated, reusable frame.
;; Agenda files, custom commands, and view options remain configured in Emacs.

;;; Code:

(require 'cl-lib)
(require 'json)
(require 'org-agenda)
(require 'subr-x)

(defconst org-agenda-alfred--builtins
  '(("a" "Agenda for current day or week")
    ("t" "All TODO entries")
    ("T" "TODO entries with a keyword")
    ("m" "Match tags or properties")
    ("M" "Match tags for TODO entries")
    ("s" "Search for keywords")
    ("S" "Search TODO entries for keywords")
    ("/" "Multi-occur in agenda files")
    ("#" "Stuck projects"))
  "Built-in agenda views offered in Alfred.")

(defun org-agenda-alfred--commands ()
  "Return available agenda commands as a JSON-encodable vector.
Custom commands override built-in keys.  Prefix groups are not runnable."
  (let ((commands
         (cl-remove-if
          (lambda (entry) (assoc (car entry) org-agenda-custom-commands))
          org-agenda-alfred--builtins)))
    (dolist (entry (org-agenda-normalize-custom-commands
                    org-agenda-custom-commands))
      (when (and (consp entry)
                 (stringp (car entry))
                 (consp (cdr entry))
                 (stringp (nth 1 entry))
                 (nth 2 entry))
        (setq commands (append commands (list (list (car entry) (nth 1 entry)))))))
    (vconcat
     (mapcar (lambda (entry)
               (list (cons "keys" (car entry))
                     (cons "description" (cadr entry))))
             commands))))

(defun org-agenda-alfred-export-to-file (path)
  "Write current agenda commands as JSON to PATH."
  (with-temp-file path
    (insert (json-encode (org-agenda-alfred--commands))))
  path)

(defun org-agenda-alfred--frame ()
  "Return the live Alfred agenda frame, creating it when necessary."
  (or (cl-find-if (lambda (frame)
                    (frame-parameter frame 'org-agenda-alfred))
                  (frame-list))
      (make-frame '((name . "Org Agenda — Alfred")
                    (org-agenda-alfred . t)))))

(defun org-agenda-alfred--quit (original &rest args)
  "Call ORIGINAL with ARGS, then close only the Alfred agenda frame.
In column view, the first quit just leaves columns as usual."
  (let ((frame (selected-frame))
        (columns org-agenda-columns-active))
    (if (not (frame-parameter frame 'org-agenda-alfred))
        (apply original args)
      ;; Prevent Org's own frame/window restoration from targeting a normal
      ;; frame when the same agenda buffer is also displayed elsewhere.
      (let ((org-agenda-window-setup 'current-window)
            (org-agenda-restore-windows-after-quit nil))
        (prog1 (apply original args)
          (when (and (not columns) (frame-live-p frame))
            (delete-frame frame)))))))

(defun org-agenda-alfred--mode (original &rest args)
  "Initialize ORIGINAL agenda mode with ARGS and isolate Alfred state.
Org normally makes agenda state buffer-local only for sticky agendas.
Use that initialization without enabling reuse of an old agenda view."
  (if (not (frame-parameter nil 'org-agenda-alfred))
      (apply original args)
    (let ((org-agenda-sticky t)
          (org-agenda-doing-sticky-redo org-agenda-keep-modes))
      (prog1 (apply original args)
        ;; Org's refresh calls need this name after launch bindings unwind.
        (setq-local org-agenda-buffer-tmp-name (buffer-name))
        (setq-local org-agenda-this-buffer-is-sticky nil)))))

(defun org-agenda-alfred--prepare-window (original &rest args)
  "Display the agenda through ORIGINAL with ARGS in its Alfred frame.
Apply the frame policy after custom command display settings take effect."
  (if (not (frame-parameter nil 'org-agenda-alfred))
      (apply original args)
    (let ((org-agenda-window-setup 'only-window)
          (org-agenda-restore-windows-after-quit nil))
      (apply original args))))

(defun org-agenda-alfred--open (keys)
  "Open KEYS in the Alfred frame, reporting deferred errors in Emacs."
  (condition-case err
      (let ((frame (org-agenda-alfred--frame)))
        (select-frame-set-input-focus frame)
        (let ((org-agenda-window-setup 'only-window)
              (org-agenda-restore-windows-after-quit nil)
              (org-agenda-buffer-name "*Org Agenda Alfred*")
              (org-agenda-buffer-tmp-name "*Org Agenda Alfred*")
              ;; Sticky agendas force shared buffer names based on the key.
              (org-agenda-sticky nil))
          (org-agenda nil (unless (string-empty-p keys) keys)))
        (when (frame-live-p frame)
          (select-frame-set-input-focus frame)))
    ((error quit)
     (message "org-agenda-alfred: %s" (error-message-string err)))))

(defun org-agenda-alfred-run (&optional keys)
  "Schedule agenda KEYS, or the dispatcher when KEYS is empty.
Defer interactive work so minibuffer prompts do not block Alfred."
  (setq keys (or keys ""))
  (unless (or (string-empty-p keys)
              (cl-find keys (org-agenda-alfred--commands)
                       :key (lambda (entry) (cdr (assoc "keys" entry)))
                       :test #'equal))
    (user-error "No org-agenda command found for key %S" keys))
  (run-at-time 0 nil #'org-agenda-alfred--open keys)
  keys)

;; Reloading the helper through emacsclient must not stack advice.
(dolist (command '(org-agenda-quit org-agenda-Quit))
  (unless (advice-member-p #'org-agenda-alfred--quit command)
    (advice-add command :around #'org-agenda-alfred--quit)))

(unless (advice-member-p #'org-agenda-alfred--mode 'org-agenda-mode)
  (advice-add 'org-agenda-mode :around #'org-agenda-alfred--mode))

(unless (advice-member-p #'org-agenda-alfred--prepare-window
                         'org-agenda-prepare-window)
  (advice-add 'org-agenda-prepare-window :around
              #'org-agenda-alfred--prepare-window))

(provide 'org-agenda-alfred)
;;; org_agenda_alfred.el ends here
