# Grumpy Vet EXIF Inspector

*Pull up a chair. Let's look at your bird photos together.*

![Three Snowy Egrets on the wing, with their caption ready to paste](screenshots/mac-snowy-egrets.jpg)

If you've ever come in from the feeder with three hundred frames of the same Blue Jay and wondered which ones are worth keeping, this little program is for you. Open a photo and it will:

- **Show you the EXIF data**, meaning the camera, lens, shutter, aperture, ISO and date, in a clean A–Z list you can check off and copy.
- **Grade the photo from 1 to 10** with an honest verdict, looking at the things a friend with a good eye would look at: is the bird sharp, is it exposed well, is it noisy, is it a good size in the frame, and does the picture *look* good.
- **Tell you what bird it is**, with how sure it is and the next couple of likely candidates.
- **Save the grade and the bird's name into the photo** and write you a caption, ready to paste into your bird group.

It won't replace your own eye. It's a second opinion from a friend who doesn't get tired at frame 287.

### What it looks like

The picture at the top is the Mac: three Snowy Egrets from the Dauphin Island ferry landing, already saved and captioned. Here's the same program on Linux (Zorin OS), with a Tufted Titmouse at the feeder who graded a 9.4:

![A Tufted Titmouse graded and captioned on Zorin OS](screenshots/zorin-tufted-titmouse.jpg)

---

## Who made this

A retired Army vet in the Florida Panhandle, with a camera, a long lens and a long career of fixing other people's computers.

Some days I photograph the regulars at my backyard feeder. The birds and I have an understanding: they get fed, I take their pictures. They're also my patient test subjects whenever I'm trying out new settings.

But my favorite days are out in the wild, photographing our feathered friends in their natural glory, the way nature intended: in the marsh, along the tree line, on the wing.

I built this with an AI as my power tool. I chose what to build and tested every board, and the AI cut the lumber. If you find a warped board, please tell me (see **Found a problem?** below).

---

## What you'll need

- **A computer running Linux Mint, Zorin OS or Ubuntu** (anything built on Ubuntu 24.04), **a Mac**, or **Windows 10/11** (new, see below).
- **8 GB of memory works, and 16 GB is comfortable.** On 8 GB machines, see the note under **If you're short on memory**.
- **About 10 GB of free disk space**, most of it for the AI models.
- **An internet connection** for the first run. After that it works offline.
- **No graphics card is needed.** It runs fine on an ordinary processor, just a little slower.

---

## Installing it

Don't worry if you're not a "terminal person." You only need to type one line, and only once.

1. **Download it.** Click this link: **[Download the ZIP](https://github.com/Grumpy-Army-Vet/grumpy-vet-exif-inspector/archive/refs/heads/main.zip)**, then unzip it wherever you like. (It's the same as the green **Code** button → **Download ZIP** at the top of the repository page. Terminal folks: `git clone` works too.)
2. **Open a terminal in that folder.** On Mint: right-click inside the folder → **Open in Terminal**.
3. **Type this and press Enter:**

   ```
   bash install_grader.sh
   ```

4. It will ask for your password once, to add a few system pieces. Then it downloads what it needs. Get a cup of coffee; it takes a few minutes.

When it says **All done**, you'll find **Grumpy Vet EXIF Inspector** in your app menu and on your desktop. On a Mac, it's in your Applications folder.

### On Windows

1. **[Download the ZIP](https://github.com/Grumpy-Army-Vet/grumpy-vet-exif-inspector/archive/refs/heads/main.zip)**, then in Downloads right-click it → **Extract All** → **Extract**.
2. In the unzipped folder, double-click **`install_windows`**. Windows hides the ending, so pick the one whose **Type** says **Windows Command Script** (leave the PowerShell script alone, it gets run for you). If Windows warns that it "protected your PC," click **More info → Run anyway**.
3. If you don't have Python 3.12, it offers to install it for you. (If you'd rather install Python yourself, get **3.12** from python.org, not the newest version: the AI parts don't support the newest one yet.)
4. It also installs ExifTool (the little program that does the writing for **Save to Photo**) and the Microsoft Visual C++ runtime the AI parts need. Windows may ask permission for that one; click **Yes**.

When it's done, **Grumpy Vet EXIF Inspector** is in your Start menu and on your desktop. To remove it, double-click **`uninstall_windows.cmd`**.

Windows support is brand new. If something goes sideways, please open an issue and include `GrumpyVetEXIF\last-run.log` from your user folder. You'll be helping the next person.

> **The first time you grade a photo or identify a bird,** it downloads its AI models, about 6 GB. Give it a few minutes that first time. After that, it's quick.

---

## Using it

1. Click the icon to open the app.
2. Click **Open Photograph** and pick a picture. JPEG works best; TIFF, PNG, HEIC and WebP work too.
3. Check the EXIF items you want and click **Generate Output**.
4. Click **Grade Photo** for the grade, and **Identify Bird** for the bird.
5. **Copy All** puts the whole report on your clipboard, ready to paste into a caption or a note.

### Saving the results into the photo

Once you've graded and identified a photo, click **Save to Photo**. It writes four entries into the photo's metadata, each on its own line, so any tool that reads metadata lists them separately:

```
Grade : 9.3
Bird  : Ruby-throated Hummingbird
Latin : Archilochus colubris
Raw   : PDC_0004.NEF
```

and adds the bird's names as keywords. Paste the raw file name from Lightroom into the **Raw file** box first if you want it recorded (the app often fills it in for you from the outing's NEF folder). It's written with ExifTool, so **your picture isn't re-compressed**: the pixels, the color profile and Lightroom's own metadata stay exactly as they were. The next time you open that photo, the app shows "Saved earlier," fills the raw file name back in, and lists Grade, Bird, Latin and Raw in the tag list on the right, in alphabetical order with everything else.

Then finding your best shots is one line in a terminal. For example, every osprey graded 8 or better, anywhere under a folder:

```
exiftool -q -r -ext jpg -if '$Grade >= 8 and $Bird =~ /osprey/i' -p '$Directory/$FileName' /path/to/your/photos
```

(Photos saved with an older version kept all of this in one long "User Comment" line. The app still reads those, and clicking **Save to Photo** again moves them over to the four separate entries.)

### A caption for your bird groups

**Copy Caption** puts the details many bird groups ask for on your clipboard, ready to paste:

```
Brown Pelican (Pelecanus occidentalis)
Ft Pickens — February 22, 2024
Nikon Z 9 · Nikon NIKKOR Z 180-600mm f/5.6-6.3 VR · 550mm · f/8 · 1/6400 s · ISO 800
```

The bird comes from **Identify Bird** (or from a photo you saved earlier), the date is the day you took it, and the place comes from the outing's folder name, like `Ft Pickens 12-08-2026`, with the date taken off. If your folders aren't named that way, the caption just leaves the place out.

### Notes for the outing

Some days the photos don't tell the whole story: the tide, the wind, the eagle that landed two feet from the truck. **File → New Notes** opens a notebook beside the app.

- Type whatever you like. It's a plain text file, so it opens anywhere, phone included.
- **Add This Photo** drops in a line for the photo you have open: the time you took it, the file, the raw file, the bird, the grade and the settings. Go through an outing and you've got a field log without typing any of that.
- **Save Notes As** starts in the outing folder with the name filled in, like `Ft Pickens 04-14-2027.txt`. After that it saves itself as you type.
- **Open Notes** brings back any notes file, years later if you like, to keep adding to it.

If you keep your outings the way I do, the notes land right beside the photos:

```
Ft Pickens 04-14-2027/
├── NEF/
├── JPEG/
├── POST PROCESS/
└── Ft Pickens 04-14-2027.txt
```

That layout helps the **Raw file** box too. Open a JPEG and the app looks in the outing's `NEF` folder for the matching raw file, by the same name (`NF00144.JPG` → `NF00144.NEF`) or by the index number on a processed photo (`Pelican - 144.jpg` → the one raw file ending in 144). It only suggests. Check it, and type over it if it's wrong.

And if you've had a morning where nothing landed in focus, there's a **Grumpy** menu. Don't expect much from it.

### What the grades mean

| Grade | Verdict |
|---|---|
| 9.0 and up | **Expert: frame it** |
| 8.0 – 8.9 | **Advanced: a keeper** |
| 6.5 – 7.9 | **Good enough for Facebook** |
| 5.0 – 6.4 | **Meh: delete with mild regret** |
| 3.5 – 4.9 | **Amateur: the bird deserved better** |
| below 3.5 | **Put the camera down: doing more harm than good** |

Don't take the low ones personally. We've all taken them. The birds forgive us, and so should you.

---

## Things worth knowing (the honest part)

Every tool has its quirks. These are the ones I know about:

- **Heavily denoised or tightly cropped photos can score low on sharpness** even when they look sharp to you. Lightroom's AI Denoise is very good at its job, and part of what it smooths away is the fine detail the sharpness check counts. If the grade says "soft" but your eye at 100% says "sharp," **trust your eye.**
- **The bird ID considers every bird species on Earth** unless you tell it otherwise. Now and then it will suggest a cousin from another continent: a Tropical Mockingbird in Florida when it's really a Northern. To limit it to your area, make a text file at `~/.exif-grader/region_birds.txt` with one bird name per line (common or scientific names both work).
- **TIFF files work, but JPEG is the better choice.** If your TIFFs look washed out, re-export them from Lightroom as **sRGB, 8-bit, with All Metadata**.
- **Raw files (NEF, CR3 and the like) aren't supported.** Develop them in Lightroom or your favorite editor first, then grade the export.
- **The title bar shows which version is running.** If something seems off, check that first. It's saved me more than once.

### If you're short on memory

On an 8 GB machine, the app takes turns: it puts the grading models away before identifying a bird, and the other way around. Switching costs a few seconds. If it ever closes suddenly, your computer probably ran out of memory, and adding swap space helps. On Mint or Zorin:

```
sudo swapoff /swapfile
sudo fallocate -l 8G /swapfile
sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
```

---

## Updating to a new version

Download the newest copy from this page (or `git pull`), then run `bash install_grader.sh` again. It puts the new version in place and skips everything that's already installed. The title bar shows which version you're running.

---

## Uninstalling it

No hard feelings. To remove it completely:

```
bash uninstall_grader.sh
```

It shows you exactly what it's going to remove (the app, its menu icon, the Python environment, and about 6 GB of AI models) and asks before deleting anything. Want to look first without changing anything? Add `--dry-run`.

**It will never touch your photos or your project folder.**

The installer also added a few small system packages that other programs might share, so the uninstaller asks before removing them, and the default is to keep them. If you're sure you want them gone:

```
sudo apt remove python3-tk python3.12-venv libimage-exiftool-perl
sudo apt autoremove
```

---

## If it won't start

Look in `~/GrumpyVetEXIF/last-run.log`. The first line tells you which version ran, and the last lines usually tell you why it stopped. That file is the best thing to include if you ask for help.

---

## Found a problem? Have an idea?

Please open an issue here on GitHub. A good report has:

- what you did,
- what you expected,
- what happened instead,
- the version from the title bar,
- and `last-run.log` if it crashed.

I spent years in QA, so I appreciate a good bug report more than I can say. A screenshot or short video helps a lot.

---

## Standing on the shoulders of others

This little program leans on a lot of generous people's work:

- **BioCLIP 2** (Imageomics Institute), which identifies the birds
- **YOLO** (Ultralytics), which finds the bird in the frame
- **pyiqa** (IQA-PyTorch), for the LAION aesthetic score and TOPIQ image quality
- **PyTorch**, **Pillow**, **OpenCV**, **NumPy** and **Tkinter**, which hold it all together

Thank you to all of them.

---

## License

MIT License: use it, change it, share it. Just keep the notice with it.

---

*Go get some good light, be patient with the birds, and be patient with yourself.*

*— Grumpy Army Vet*
