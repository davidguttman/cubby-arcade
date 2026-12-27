// Spoken rendezvous names, never encryption keys. Keep words short and distinct by ear.
'use strict';
(function (root) {
  const words = `
    academy accent acorn acrobat action active actor address airport alarm album alert
    alley almond alpaca amber anchor angel animal ankle antler apple apricot april
    apron arcade arch arena arrow artist atlas august autumn avocado axle baboon
    bacon badge badger bag bagel bagpipe balance balloon bamboo banana band bandit
    banjo bank banner barge bark barley barn barrel basin basket bassoon bat
    bath baton battery beach beacon bean beetle bell belt bench bend bib
    bicycle bike bingo biplane birch bird biscuit bison blanket blaze blazer blender
    blink block bloom boat bobcat bold bolt bonsai book booster boot border
    botany bottle bounce bouncy bowl bowler box branch brave breeze brick bridge
    bright bronze brook broth brownie brunch brush bubble bucket buckle bud buffalo
    bug buggy bugle build bulldog bumper bundle bunny burger burst bus bush
    busy butter button cabbage cabin cable cactus cake call camel camera camp
    canary candle canoe canyon cap cape captain carbon card carpet carrot carry
    cart carving cashew castle cat catch cave cedar celery cement central chain
    chair chance chapel chase cheer cheese cheetah chef cherry chess chest chick
    chicken chill chimney chin chirp circle circus city clam clap class claw
    clay clean clever cliff clip closet cloth cloud cloudy clover clown club
    coal coast coaster cobalt cobra cocoa coconut cold comb comedy comet compass
    concert condor cone cook cookie cool copper copy coral corn corner cotton
    couch cougar country coupon cousin cowboy coyote cozy crab cradle crane crater
    crawl crayon cream cross crow crowd crown crunchy crystal cube cuddle cup
    curl curly curtain custard cycle dairy daisy dance dancer dart date decoder
    den denim dentist desk dessert diamond diary dice dig digit dill dimple
    diner dinner dirt dish dive dock doctor dolphin dome domino donkey doodle
    door dotted dove dragon draw drawer dream drill drip drive driver drop
    drum dry dune dusk dust eagle early earmuff earth easel echo eclipse
    eel egg elbow elf elk elm emerald emu end energy engine eraser
    evening event face falcon fall family fan fancy farm farmer fast faucet
    feather feel fence fern ferret fiddle field fig film filter finch find
    finger firefly fish fizz flag flame flash flavor fleece flight flip float
    flock floor floppy fluffy flute fog foggy folder food forest fort fossil
    fox frame freezer fresh fridge friend frisbee frog frost frozen fruit fuel
    fun funny furry fuzzy galaxy game garage garden garlic gate gecko gem
    gentle gerbil giant giggle giraffe glass glide glider glove glow glue goal
    goat goblin gold golden golf good goose gopher gorilla gown grand granite
    granola grape grass green ground group grove grow guava guide guitar gum
    hallway hammer hamster hand handle hanger happy harbor harp harvest hat hawk
    heart helmet heron hide highway hike hill hinge hippo hold holiday home
    honey hoof hoop hop horn hornet horse hotel hound house huddle hum
    hut ice icy iguana indigo ink insect iron island ivory ivy jacket
    jaguar jam jar jelly jet jewel jog joke joy jug juice juicy
    july jump june jungle ketchup kettle kick kind king kitchen kite kitten
    kiwi koala label ladder ladle ladybug lagoon lake lamb lamp land lane
    lantern laptop large late laugh lawn leaf learn leg lemon lemur lens
    leopard lettuce library lid lift light lilac lily lime line lion lip
    list listen little lizard llama loaf lobster lock log long look lucky
    lumber lunch machine magic magnet magpie mailbox maker mammoth mango mantis map
    maple marble march marker market mask match meadow meal melon menu mermaid
    meteor milk mint mirror mitten mix mixer monkey monster month moon moose
    morning moss motel moth mouse movie mud muffin mug mule museum music
    muskrat mustard nachos nail nap napkin nation nature navy neat nest net
    newt noise noodle noon number nurse nutmeg oak oat oatmeal ocean octopus
    office olive omelet onion open orange orbit orca orchid ostrich otter outdoor
    oval oven owl oyster pack page paint palace palm pan pancake panda
    panther pants papaya paper parade park parrot parsley party pasta pastry path
    pattern peacock peanut pearl pebble pecan pelican pen pencil penguin pepper pet
    petal phone photo piano pick pickle picnic pie pigeon piglet pillow pilot
    pine pink pirate pitcher pizza planet plank plant plastic plate platter play
    plug plum pocket polar pond pony pool pop popcorn poppy porch possum
    post poster pot potato pouch pretty pretzel prince prize proud prune pudding
    puddle puff puffin pull pumpkin puppet puppy purple purse push puzzle python
    quail quartz quick quiet rabbit raccoon race racket radio radish raft rainbow
    rainy raisin ranch raven ravioli ready rest rhino rhyme ribbon rice rider
    ridge river robin robot rock rocket roof room rooster rope round rubber
    ruby rug ruler run saddle sage sailor salad salmon salsa salt salty
    sand sandal sausage scarf school science scoop scooter screen scrub scuba seal
    seat seed seek seesaw sesame shake shape share shark shed sheep shelf
    shell shine shiny ship shop shout shovel shower shrimp shrub signal silky
    silver simple sing singer skate ski skip skirt skunk sky sled sleep
    sleepy slide slip slipper sloth slow smart smile smooth snack snail snake
    sneaker snow snowman snowy soap soccer sock soda sofa soft soil song
    sound soup spade spark sparrow special spice spicy spider spin spinach splash
    sponge spoon spot spring spruce square squash squid stack stamp star start
    stem step stick sticker stir stone stop store stork storm stove straw
    stream street stretch string stripe stump subway sugar summer summit sunny swan
    sweater swim swing swirl switch syrup table tablet taco tadpole tall tap
    tape taxi teacher team teddy tennis tent termite thermos thorn throw thunder
    ticket tie tiger timer tin tiny tire toast toaster today token tomato
    tool tooth toucan towel tower tractor trail train tray tree trophy trout
    truck trumpet tub tuba tulip tunnel turkey turn turnip turtle twig twinkle
    twist unicorn uniform valley van vanilla vapor vest video village vine vinegar
    violet violin vulture waffle wagon waiter wake walk wall wallet walnut walrus
    wand warm wash wasp watch water wave wavy weasel wheat wheel whisper
    whistle wiggle willow window windy wing winter wire wise wizard wolf wool
    world worm wrench writer yak yard yarn yawn year yeti yogurt zebra
    zigzag zip zipper zoo
  `.trim().split(/\s+/);

  function diagnosticWords(random) {
    const pool = words.slice(), picked = [];
    for (let attempt = 0; attempt < 16; attempt++) {
      const [high, low] = random(2);
      const value = high * 256 + low;
      // Use only whole multiples of the remaining vocabulary for an even draw.
      if (value >= 65536 - 65536 % pool.length) continue;
      picked.push(pool.splice(value % pool.length, 1)[0]);
      if (picked.length === 3) return picked.join(' ');
    }
    throw Error('Could not draw a support code');
  }

  if (typeof module === 'object' && module.exports) module.exports = diagnosticWords;
  else root.diagnosticWords = diagnosticWords;
})(globalThis);
