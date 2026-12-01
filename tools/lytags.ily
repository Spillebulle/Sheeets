%% Every printed object says what it is, in the SVG LilyPond writes.
%%
%% `tools/labels.py` puts this in front of a LilyPond source and engraves it
%% with `-dbackend=svg`.  Each grob then sits in a `<g>` that carries its name,
%% the staff and voice it was made in, the moment it sounds at, and -- for a
%% note or a rest -- the value, dots and tuplet ratio of the event that caused
%% it.  The picture gives where it is; this gives what it means.  Nothing here
%% changes the layout: the PDF engraved from the same source without it is the
%% same page (checked by drawing the boxes over it, NOTES.md).

#(define (sheeets-frac m)
   (let ((n (ly:moment-main-numerator m)) (d (ly:moment-main-denominator m)))
     (string-append (number->string n) "/" (number->string d))))

#(define (sheeets-up context name)
   (cond ((not (ly:context? context)) #f)
         ((eq? (ly:context-name context) name) context)
         (else (sheeets-up (ly:context-parent context) name))))

#(define (sheeets-staff context)
   (or (sheeets-up context 'Staff) (sheeets-up context 'DrumStaff)
       (sheeets-up context 'RhythmicStaff) (sheeets-up context 'TabStaff)))

#(define (sheeets-fifths context)
   (let ((alts (ly:context-property context 'keyAlterations '())))
     (apply + (map (lambda (a) (let ((v (cdr a))) (cond ((> v 0) 1) ((< v 0) -1) (else 0)))) alts))))

#(define (sheeets-tags grob source)
   (let* ((context (ly:translator-context source))
          (staff (sheeets-staff context))
          (name (grob::name grob))
          (now (ly:context-current-moment context))
          (mp (ly:context-property context 'measurePosition (ly:make-moment 0)))
          (ev (ly:grob-property grob 'cause #f))
          (base `((data-n . ,(symbol->string name))
                  (data-ctx . ,(string-append (symbol->string (ly:context-name context)) ":" (ly:context-id context)))
                  (data-staff . ,(if staff (ly:context-id staff) ""))
                  (data-mom . ,(sheeets-frac now))
                  (data-gr . ,(number->string (ly:moment-grace now)))
                  (data-mp . ,(sheeets-frac mp))
                  (data-bar . ,(number->string (ly:context-property context 'currentBarNumber 0)))))
          (more '()))
     (if (and (ly:stream-event? ev) (ly:duration? (ly:event-property ev 'duration #f)))
         (let ((d (ly:event-property ev 'duration)))
           (set! more (append more
             `((data-log . ,(number->string (ly:duration-log d)))
               (data-dots . ,(number->string (ly:duration-dot-count d)))
               (data-scale . ,(number->string (ly:duration-scale d))))))))
     (if (and (ly:stream-event? ev) (ly:pitch? (ly:event-property ev 'pitch #f)))
         (let ((p (ly:event-property ev 'pitch)))
           (set! more (append more
             `((data-pitch . ,(string-append (number->string (ly:pitch-octave p)) " "
                                              (number->string (ly:pitch-notename p)) " "
                                              (number->string (ly:pitch-alteration p)))))))))
     (if (and (ly:stream-event? ev)
              (any (lambda (a) (ly:in-event-class? a 'tie-event)) (ly:event-property ev 'articulations '())))
         (set! more (append more '((data-tie . "1")))))
     (if (and (ly:stream-event? ev) (number? (ly:event-property ev 'numerator #f))
              (number? (ly:event-property ev 'denominator #f)))
         (set! more (append more
           `((data-tup . ,(string-append (number->string (ly:event-property ev 'denominator)) "/"
                                         (number->string (ly:event-property ev 'numerator))))))))
     (if (and (eq? name 'NoteHead) (not (zero? (ly:moment-grace now)))
              (equal? "grace" (ly:assoc-get 'stroke-style (ly:context-grob-definition context 'Flag) #f)))
         (set! more (append more '((data-slash . "1")))))
     (if (eq? name 'NoteHead)
         (set! more (append more
           `((data-pos . ,(number->string (ly:grob-property grob 'staff-position 0)))
             (data-style . ,(let ((s (ly:grob-property grob 'style #f))) (if (symbol? s) (symbol->string s) "")))))))
     (if (and staff (memq name '(Clef CueClef)))
         (set! more (append more
           `((data-glyph . ,(ly:context-property staff 'clefGlyph ""))
             (data-clefpos . ,(number->string (ly:context-property staff 'clefPosition 0)))
             (data-cleftr . ,(number->string (ly:context-property staff 'clefTransposition 0)))))))
     (if (and staff (memq name '(Clef KeySignature KeyCancellation StaffSymbol TimeSignature BarLine)))
         (let ((f (ly:context-property staff 'timeSignatureFraction '(4 . 4))))
           (set! more (append more
             `((data-fifths . ,(number->string (sheeets-fifths staff)))
               (data-time . ,(string-append (number->string (car f)) "/" (number->string (cdr f)))))))))
     (if (eq? name 'StaffSymbol)
         (set! more (append more
           `((data-lines . ,(number->string (ly:grob-property grob 'line-count 5)))))))
     (append base more)))

#(define (sheeets-tagger context)
   (make-engraver
    (acknowledgers
     ((grob-interface engraver grob source)
      (ly:grob-set-property! grob 'output-attributes (sheeets-tags grob source))))))

\layout {
  \context { \Score \consists #sheeets-tagger }
}
